"""Internet-facing user portal API.

Two zones:
  * /api/portal/public/*  -- no auth (signup, and reading the public signup form
    definition). This is the only unauthenticated surface besides login.
  * /api/portal/*         -- requires a logged-in 'user' (or higher). Upload a
    submission (with a server-side double-check step) and request a report using
    one of the super-admin-defined patterns.

The admin project's own routers stay gated to auditor/super_admin, so a plain
user hitting them gets 403 -- the "admin side isn't exposed to users" rule is
enforced by role, on one server.
"""
import datetime as dt
import os
import re

from fastapi import (APIRouter, Depends, File, Form, HTTPException, Request,
                    UploadFile)
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from .. import models
from ..auth import get_current_user, require_roles
from ..database import get_db, DATA_ROOT
from ..engine.audit import audit_submission
from ..engine.rules import load_catalog
from ..extraction.excel_parser import parse_utilization_report
from ..extraction.normalize import match_invoices
from ..extraction.pdf_parser import extract_invoice
from ..security import limiter
from ..serialize import submission_detail
from ..validators import assert_looks_like_pdf, assert_looks_like_xlsx

public = APIRouter(prefix="/api/portal/public")
router = APIRouter(prefix="/api/portal")

# a user must at least be a 'user'; auditors/super-admins pass too
portal_access = require_roles(*models.ALL_ROLES)

MAX_BYTES = 15 * 1024 * 1024
SAFE = re.compile(r"[^A-Za-z0-9_.\-]")


def _safe_name(name):
    return SAFE.sub("_", os.path.basename(name or "file"))[:120]


# ---- Public: signup form definition + submit -----------------------------

@public.get("/form/signup")
def signup_form(db: Session = Depends(get_db)):
    f = db.query(models.FormConfig).filter_by(key="signup").first()
    if not f:
        # sensible default if the super-admin hasn't customized it yet
        return {"key": "signup", "title": "Create your account",
                "fields": [
                    {"name": "full_name", "label": "Full name", "type": "text",
                     "required": True},
                    {"name": "organization", "label": "Organization", "type": "text",
                     "required": False},
                ]}
    return {"key": f.key, "title": f.title, "fields": f.fields}


class SignupBody(BaseModel):
    email: EmailStr
    form_data: dict = Field(default_factory=dict)


@public.post("/signup")
@limiter.limit("5/hour")
def submit_signup(request: Request, body: SignupBody, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.query(models.User).filter_by(email=email).first():
        # don't reveal too much, but a clear message is fine here
        raise HTTPException(409, "An account with this email already exists.")
    existing = (db.query(models.SignupRequest)
                .filter_by(email=email, status="pending").first())
    if existing:
        raise HTTPException(409, "A signup request for this email is already pending.")
    db.add(models.SignupRequest(email=email, form_data=body.form_data or {},
                                status="pending"))
    db.commit()
    return {"ok": True,
            "message": "Thanks! Your request is pending approval. "
                       "You'll receive your login details by email once approved."}


# ---- Authenticated user: report patterns ---------------------------------

@router.get("/report-patterns")
def report_patterns(db: Session = Depends(get_db),
                    user: models.User = Depends(portal_access)):
    rows = db.query(models.ReportTemplate).filter_by(is_active=True).all()
    return [{"key": t.key, "name": t.name, "description": t.description} for t in rows]


@router.get("/upload-form")
def upload_form(db: Session = Depends(get_db),
                user: models.User = Depends(portal_access)):
    f = db.query(models.FormConfig).filter_by(key="upload").first()
    if not f:
        return {"key": "upload", "title": "Submit documents", "fields": []}
    return {"key": f.key, "title": f.title, "fields": f.fields}


# ---- Authenticated user: upload with double-check ------------------------
#
# "add double checking": the client uploads, we run the SAME extraction the
# admin pipeline uses, and instead of committing blindly we return a summary
# for the user to confirm. Only a second call with confirm=true actually
# commits the submission + audit. This prevents accidental / malformed
# submissions from silently entering the queue.

async def _read_capped(upload: UploadFile) -> bytes:
    data = await upload.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"{upload.filename} exceeds the 15MB limit")
    return data


@router.post("/submissions/precheck")
async def precheck_submission(
    project_id: int = Form(...),
    quarter: str = Form(...),
    utilization_report: UploadFile = File(...),
    invoices: list[UploadFile] = File(default_factory=list),
    db: Session = Depends(get_db),
    user: models.User = Depends(portal_access),
):
    """First half of the double-check: validate + parse WITHOUT saving anything.
    Returns what we understood so the user can confirm before it's committed."""
    project = db.get(models.Project, project_id)
    if not project:
        raise HTTPException(404, "project not found")
    if not utilization_report.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(422, "utilization report must be a .xlsx file")

    data = await _read_capped(utilization_report)
    assert_looks_like_xlsx(data, utilization_report.filename)
    tmp = os.path.join("/tmp", f"precheck_{user.id}_{_safe_name(utilization_report.filename)}")
    with open(tmp, "wb") as fh:
        fh.write(data)
    try:
        _, rows = parse_utilization_report(tmp)
    except Exception as e:
        raise HTTPException(422, f"couldn't read the utilization report: {e}")
    finally:
        os.remove(tmp)
    if not rows:
        raise HTTPException(422, "no expense rows found -- check the report layout")

    pdfs = [u for u in invoices if u.filename.lower().endswith(".pdf")]
    return {
        "ok": True,
        "project": {"id": project.id, "code": project.code, "name": project.name},
        "quarter": quarter,
        "line_items": len(rows),
        "total_amount": round(sum(r.get("amount") or 0 for r in rows), 2),
        "invoice_pdfs": len(pdfs),
        "confirm_hint": "Review the figures above, then submit with confirm=true.",
    }


@router.post("/submissions/upload")
async def upload_submission(
    project_id: int = Form(...),
    quarter: str = Form(...),
    period_start: str = Form(...),
    period_end: str = Form(...),
    submitted_at: str = Form(...),
    confirm: bool = Form(False),
    utilization_report: UploadFile = File(...),
    invoices: list[UploadFile] = File(default_factory=list),
    db: Session = Depends(get_db),
    user: models.User = Depends(portal_access),
):
    """Second half of the double-check: only commits when confirm=true."""
    if not confirm:
        raise HTTPException(428, "confirmation required -- run precheck and resubmit "
                                 "with confirm=true")
    project = db.get(models.Project, project_id)
    if not project:
        raise HTTPException(404, "project not found")
    if not utilization_report.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(422, "utilization report must be a .xlsx file")

    upload_root = os.path.join(DATA_ROOT, "uploads")
    qdir = os.path.join(upload_root, project.code, quarter)
    os.makedirs(qdir, exist_ok=True)

    xls_data = await _read_capped(utilization_report)
    assert_looks_like_xlsx(xls_data, utilization_report.filename)
    xls_path = os.path.join(qdir, f"utilization_{_safe_name(utilization_report.filename)}")
    with open(xls_path, "wb") as fh:
        fh.write(xls_data)

    try:
        _, rows = parse_utilization_report(xls_path)
    except Exception as e:
        raise HTTPException(422, f"couldn't read the utilization report: {e}")
    if not rows:
        raise HTTPException(422, "no expense rows found")

    sub = models.Submission(
        project_id=project.id, quarter=quarter,
        period_start=dt.date.fromisoformat(period_start),
        period_end=dt.date.fromisoformat(period_end),
        submitted_at=dt.date.fromisoformat(submitted_at),
        excel_path=os.path.relpath(xls_path, DATA_ROOT), status="pending")
    db.add(sub); db.flush()

    for r in rows:
        db.add(models.ReportedExpense(submission_id=sub.id, **r))

    for i, up in enumerate(invoices):
        if not up.filename.lower().endswith(".pdf"):
            continue
        inv_data = await _read_capped(up)
        assert_looks_like_pdf(inv_data, up.filename)
        inv_path = os.path.join(qdir, f"inv{i}_{_safe_name(up.filename)}")
        with open(inv_path, "wb") as fh:
            fh.write(inv_data)
        try:
            info = extract_invoice(inv_path)
        except Exception:
            continue
        info["file_path"] = os.path.relpath(info["file_path"], DATA_ROOT)
        db.add(models.Invoice(submission_id=sub.id, **info))
    db.flush()

    match_invoices(list(sub.expenses), list(sub.invoices))
    db.commit()
    audit_submission(db, sub, load_catalog())
    db.commit()

    return {"ok": True, "submission": submission_detail(sub)}


# ---- Authenticated user: their submissions + request a report ------------

@router.get("/my-submissions")
def my_submissions(db: Session = Depends(get_db),
                   user: models.User = Depends(portal_access)):
    """Every submission, newest first. (Ownership scoping can be tightened once
    submissions carry an owner column; for now the portal shows the shared
    queue read-only.)"""
    subs = (db.query(models.Submission)
            .order_by(models.Submission.id.desc()).all())
    out = []
    for s in subs:
        out.append({
            "id": s.id,
            "project_code": s.project.code if s.project else None,
            "project_name": s.project.name if s.project else None,
            "quarter": s.quarter,
            "status": s.status,
            "risk_band": s.risk_band,
            "risk_score": s.risk_score,
            "submitted_at": str(s.submitted_at) if s.submitted_at else None,
        })
    return out


@router.get("/submissions/{sid}/report")
def request_report(sid: int, pattern: str = "standard",
                   db: Session = Depends(get_db),
                   user: models.User = Depends(portal_access)):
    """Generate the findings report for a submission using a super-admin-defined
    pattern. Delegates to the shared report builder so the portal and the audit
    workspace produce identical documents from the same code path."""
    s = db.get(models.Submission, sid)
    if not s:
        raise HTTPException(404, "submission not found")
    tpl = db.query(models.ReportTemplate).filter_by(key=pattern, is_active=True).first()
    if not tpl:
        # fall back to standard rather than failing if the pattern was removed
        tpl = db.query(models.ReportTemplate).filter_by(key="standard").first()
    layout = tpl.layout if tpl else {}
    from .reports import build_findings_pdf
    return build_findings_pdf(s, layout)


# ═══════════════════════════════════════════════════════════════════════════
# EXPANDED SCOPE — user side of a live project: my projects, periodic progress
# uploads (performance + bills + objective checklist), close-out.
# ═══════════════════════════════════════════════════════════════════════════

@router.get("/my-projects")
def my_projects(db: Session = Depends(get_db), user: models.User = Depends(portal_access)):
    """Live projects owned by this applicant."""
    rows = db.query(models.Project).filter_by(owner_user_id=user.id).all()
    out = []
    for p in rows:
        objs = db.query(models.Objective).filter_by(project_id=p.id).count()
        out.append({"id": p.id, "code": p.code, "name": p.name, "status": p.status,
                    "total_budget": p.total_budget, "objectives": objs,
                    "funds_cleared": p.funds_cleared})
    return out


@router.post("/projects/{pid}/progress")
async def submit_progress(
    pid: int,
    period_label: str = Form(...),
    narrative: str = Form(""),
    objective_ticks: str = Form(""),          # comma-separated objective ids marked done
    utilization_report: UploadFile = File(default=None),
    invoices: list[UploadFile] = File(default_factory=list),
    db: Session = Depends(get_db),
    user: models.User = Depends(portal_access),
):
    """A periodic progress upload: a performance narrative, the objective
    checklist ticks, and (optionally) a bills submission that reuses the exact
    financial extraction/audit pipeline. Surfaces on the Monitoring portal."""
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    if project.owner_user_id != user.id:
        raise HTTPException(403, "not your project")

    ticks = [int(x) for x in objective_ticks.split(",") if x.strip().isdigit()]

    submission_id = None
    if utilization_report is not None:
        # reuse the audit pipeline for the bills
        upload_root = os.path.join(DATA_ROOT, "uploads")
        qdir = os.path.join(upload_root, project.code, _safe_name(period_label))
        os.makedirs(qdir, exist_ok=True)
        xls_data = await _read_capped(utilization_report)
        assert_looks_like_xlsx(xls_data, utilization_report.filename)
        xls_path = os.path.join(qdir, f"utilization_{_safe_name(utilization_report.filename)}")
        with open(xls_path, "wb") as fh:
            fh.write(xls_data)
        try:
            _, rows = parse_utilization_report(xls_path)
        except Exception as e:
            raise HTTPException(422, f"couldn't read the utilization report: {e}")
        sub = models.Submission(
            project_id=project.id, quarter=period_label,
            period_start=project.start_date, period_end=project.end_date or project.start_date,
            submitted_at=dt.date.today(),
            excel_path=os.path.relpath(xls_path, DATA_ROOT), status="pending")
        db.add(sub); db.flush()
        for r in rows:
            db.add(models.ReportedExpense(submission_id=sub.id, **r))
        for i, up in enumerate(invoices):
            if not up.filename.lower().endswith(".pdf"):
                continue
            inv_data = await _read_capped(up)
            assert_looks_like_pdf(inv_data, up.filename)
            inv_path = os.path.join(qdir, f"inv{i}_{_safe_name(up.filename)}")
            with open(inv_path, "wb") as fh:
                fh.write(inv_data)
            try:
                info = extract_invoice(inv_path)
            except Exception:
                continue
            info["file_path"] = os.path.relpath(info["file_path"], DATA_ROOT)
            db.add(models.Invoice(submission_id=sub.id, **info))
        db.flush()
        match_invoices(list(sub.expenses), list(sub.invoices))
        submission_id = sub.id

    pu = models.ProgressUpload(project_id=pid, user_id=user.id, period_label=period_label,
                              narrative=narrative, objective_ticks=ticks,
                              submission_id=submission_id, status="submitted")
    db.add(pu); db.flush()

    from ..services import log_event, notify
    log_event(db, "progress.uploaded", user.username, user.role,
              f"Progress uploaded: {period_label}", project_id=pid, commit=False)
    for mon in db.query(models.User).filter_by(role=models.ROLE_MONITORING, is_active=True):
        notify(db, mon.id, "progress.new", "New progress upload to review",
               f"{project.code}: {period_label}", link=f"monitoring:upload:{pu.id}", commit=False)
    db.commit()
    return {"ok": True, "progress_upload_id": pu.id, "submission_id": submission_id}
