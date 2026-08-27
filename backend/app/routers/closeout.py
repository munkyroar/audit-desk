"""Project close-out: the finance/evaluation step that ends a project — a final
report, a completion letter, and a 'no funds remaining' sign-off.
"""
import datetime as dt
import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, HRFlowable
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..auth import require_roles, require_evaluation, get_current_user
from ..database import get_db
from ..engine.performance import objective_completion
from ..services import log_event, notify

router = APIRouter(prefix="/api/closeout")

# finance or evaluation (or super_admin) may run a close-out
can_close = require_roles(models.ROLE_FINANCE, models.ROLE_EVALUATION,
                         models.ROLE_AUDITOR, models.ROLE_SUPER_ADMIN)
any_role = require_roles(*models.ALL_ROLES)


@router.get("/project/{pid}/status")
def closeout_status(pid: int, db: Session = Depends(get_db),
                    user: models.User = Depends(any_role)):
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    released = db.query(func.coalesce(func.sum(models.Disbursement.amount), 0.0))\
                 .filter_by(project_id=pid).scalar() or 0.0
    completion = objective_completion(db, p)
    open_flags = db.query(models.Flag).filter_by(project_id=pid, status="open").count()
    all_met = completion and all(c["status"] == "complete" for c in completion)
    return {"project_id": pid, "code": p.code, "status": p.status,
            "budget": p.total_budget, "released": released,
            "remaining": (p.total_budget or 0) - released,
            "funds_cleared": p.funds_cleared, "open_flags": open_flags,
            "objectives_complete": all_met, "completion": completion,
            "can_close": all_met and open_flags == 0}


@router.post("/project/{pid}/clear-funds")
def clear_funds(pid: int, db: Session = Depends(get_db),
                actor: models.User = Depends(can_close)):
    """Finance signs off that no funds remain / accounts reconciled."""
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    p.funds_cleared = True
    log_event(db, "project.funds_cleared", actor.username, actor.role,
              "Funds cleared / accounts reconciled", project_id=pid)
    return {"ok": True, "funds_cleared": True}


@router.post("/project/{pid}/close")
def close_project(pid: int, db: Session = Depends(get_db),
                  actor: models.User = Depends(can_close)):
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    if not p.funds_cleared:
        raise HTTPException(409, "funds must be cleared before closing")
    p.status = "closed"; p.closed_at = dt.datetime.utcnow()
    log_event(db, "project.closed", actor.username, actor.role,
              "Project closed", project_id=pid, commit=False)
    if p.owner_user_id:
        notify(db, p.owner_user_id, "project.closed", "Project closed",
               f"{p.code} has been formally closed. Thank you.",
               link=f"projects:project:{pid}", email=True, commit=False)
    db.commit()
    return {"ok": True, "status": "closed"}


def _doc(title_lines, body_blocks, filename):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=inch, rightMargin=inch,
                            topMargin=inch)
    ss = getSampleStyleSheet()
    accent = "#B26A00"
    h = ParagraphStyle("h", parent=ss["Title"], fontSize=16, textColor=accent, spaceAfter=4)
    sub = ParagraphStyle("sub", parent=ss["Normal"], fontSize=9, textColor="#5C6B66")
    body = ParagraphStyle("b", parent=ss["Normal"], fontSize=10.5, leading=15, spaceAfter=8)
    el = [Paragraph(title_lines[0], h)]
    for s in title_lines[1:]:
        el.append(Paragraph(s, sub))
    el += [Spacer(1, 10), HRFlowable(width="100%", color="#B8C4BF"), Spacer(1, 10)]
    for b in body_blocks:
        el.append(Paragraph(b, body))
    doc.build(el)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/project/{pid}/final-report")
def final_report(pid: int, db: Session = Depends(get_db),
                 user: models.User = Depends(any_role)):
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    released = db.query(func.coalesce(func.sum(models.Disbursement.amount), 0.0))\
                 .filter_by(project_id=pid).scalar() or 0.0
    completion = objective_completion(db, p)
    obj_lines = "; ".join(f"{c['title']} ({c['status']}, {c['kpis_met']}/{c['kpis_total']} KPIs)"
                          for c in completion) or "No objectives recorded."
    flags = db.query(models.Flag).filter_by(project_id=pid).count()
    confirmed = db.query(models.Flag).filter_by(project_id=pid, status="confirmed").count()
    return _doc(
        [f"Final Project Report — {p.code}", p.name,
         f"Generated {dt.datetime.utcnow():%Y-%m-%d}"],
        [f"<b>Project:</b> {p.code} — {p.name}",
         f"<b>Budget:</b> {p.total_budget:,.2f} &nbsp; <b>Released:</b> {released:,.2f} &nbsp; "
         f"<b>Remaining:</b> {(p.total_budget or 0)-released:,.2f}",
         f"<b>Objectives:</b> {obj_lines}",
         f"<b>Findings:</b> {flags} raised over the project lifetime, {confirmed} confirmed.",
         f"<b>Status:</b> {p.status}. Funds cleared: {'yes' if p.funds_cleared else 'no'}.",
         "This report summarizes the project's delivery against its objectives and KPIs and "
         "the financial disbursement record. It is generated from the project timeline."],
        f"{p.code}_final_report.pdf")


@router.get("/project/{pid}/completion-letter")
def completion_letter(pid: int, db: Session = Depends(get_db),
                      user: models.User = Depends(any_role)):
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    owner = db.get(models.User, p.owner_user_id) if p.owner_user_id else None
    return _doc(
        ["Letter of Completion", "Project Funding Agency",
         f"{dt.datetime.utcnow():%Y-%m-%d}"],
        [f"To: {owner.display_name if owner else 'Project Owner'}",
         f"This letter certifies that project <b>{p.code} — {p.name}</b> has been completed "
         f"and formally closed.",
         "All contracted objectives have been reviewed and the associated financial records "
         "reconciled. No further funds remain to be disbursed under this grant.",
         "We thank you for your work on this project.",
         "<br/><br/>_______________________<br/>Authorized Signatory, Finance Division"],
        f"{p.code}_completion_letter.pdf")
