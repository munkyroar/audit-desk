"""Finance division: release disbursements against a project budget and manage
the movable usage bar.

The usage bar is a per-project threshold (default 80%, but Finance can set any
value and change it mid-project). When cumulative disbursement crosses the
threshold, the bar LOCKS: no further change to the threshold is allowed until
BOTH the monitoring and evaluation divisions re-approve. This enforces the
"can't just keep raising the ceiling to release more money" control.
"""
import datetime as dt
import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..auth import (require_finance, require_monitoring, require_evaluation,
                    require_finance_read, require_roles, log_action)
from ..database import get_db, DATA_ROOT
from ..extraction.spending_parser import parse_spending_sheet
from ..services import log_event, notify

router = APIRouter(prefix="/api/finance", dependencies=[Depends(require_finance_read)])
# separate router for the re-approval actions (monitoring & evaluation reach these)
approve_router = APIRouter(prefix="/api/usage-bar")
# phases/categories/spending: reachable by the project owner (applicant) AND staff,
# so the applicant can divide funding and upload spend; guarded per-handler.
plan_router = APIRouter(prefix="/api/finance-plan")


def _released(db, project_id):
    return db.query(func.coalesce(func.sum(models.Disbursement.amount), 0.0))\
             .filter_by(project_id=project_id).scalar() or 0.0


def _bar_state(db, project):
    bar = db.query(models.UsageBar).filter_by(project_id=project.id).first()
    if not bar:
        bar = models.UsageBar(project_id=project.id, threshold_pct=80.0)
        db.add(bar); db.commit()
    released = _released(db, project.id)
    budget = project.total_budget or 0.0
    used_pct = (released / budget * 100.0) if budget else 0.0
    return bar, released, budget, used_pct


def _bar_out(project, bar, released, budget, used_pct):
    return {"project_id": project.id, "code": project.code,
            "total_budget": budget, "released": released,
            "used_pct": round(used_pct, 1), "threshold_pct": bar.threshold_pct,
            "locked": bar.locked, "mon_ok": bar.mon_ok, "eval_ok": bar.eval_ok,
            "over_threshold": used_pct >= bar.threshold_pct}


@router.get("/projects")
def finance_projects(db: Session = Depends(get_db)):
    """All live projects with their budget usage and bar state."""
    out = []
    for p in db.query(models.Project).filter(models.Project.status != "closed").all():
        bar, released, budget, used_pct = _bar_state(db, p)
        out.append(_bar_out(p, bar, released, budget, used_pct))
    return out


@router.get("/projects/{pid}")
def finance_project(pid: int, db: Session = Depends(get_db)):
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    bar, released, budget, used_pct = _bar_state(db, p)
    disb = (db.query(models.Disbursement).filter_by(project_id=pid)
            .order_by(models.Disbursement.released_at.desc()).all())
    d = _bar_out(p, bar, released, budget, used_pct)
    d["disbursements"] = [{"id": x.id, "amount": x.amount, "note": x.note,
                           "released_by": x.released_by,
                           "released_at": str(x.released_at)} for x in disb]
    return d


class DisburseBody(BaseModel):
    amount: float
    note: str = ""


@router.post("/projects/{pid}/disburse")
def disburse(pid: int, body: DisburseBody, db: Session = Depends(get_db),
             actor: models.User = Depends(require_finance)):
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    if body.amount <= 0:
        raise HTTPException(422, "amount must be positive")
    bar, released, budget, used_pct = _bar_state(db, p)

    # if the bar is locked (already over threshold, awaiting re-approval), block
    if bar.locked:
        raise HTTPException(409, "usage bar is locked pending monitoring + "
                                 "evaluation re-approval; cannot disburse further")

    new_total = released + body.amount
    new_pct = (new_total / budget * 100.0) if budget else 0.0

    db.add(models.Disbursement(project_id=pid, amount=body.amount, note=body.note,
                               released_by=actor.username))
    # crossing the threshold locks the bar and asks both divisions to re-approve
    if budget and new_pct >= bar.threshold_pct and not bar.locked:
        bar.locked = True; bar.mon_ok = False; bar.eval_ok = False
        for role in (models.ROLE_MONITORING, models.ROLE_EVALUATION):
            for staff in db.query(models.User).filter_by(role=role, is_active=True):
                notify(db, staff.id, "usage_bar.locked",
                       f"Usage bar locked: {p.code}",
                       f"{p.code} has reached {new_pct:.0f}% of budget. "
                       f"Re-approval needed before more funds release.",
                       link=f"projects:project:{pid}", commit=False)
        log_event(db, "usage_bar.locked", actor.username, actor.role,
                  f"Crossed {bar.threshold_pct:.0f}% — bar locked", project_id=pid, commit=False)
    log_event(db, "disbursement.released", actor.username, actor.role,
              f"Released {body.amount:g} ({new_pct:.0f}% of budget)", project_id=pid,
              commit=False)
    db.commit()
    log_action(db, actor.username, "finance.disburse", p.code, amount=body.amount)
    bar, released, budget, used_pct = _bar_state(db, p)
    return _bar_out(p, bar, released, budget, used_pct)


class ThresholdBody(BaseModel):
    threshold_pct: float


@router.put("/projects/{pid}/threshold")
def set_threshold(pid: int, body: ThresholdBody, db: Session = Depends(get_db),
                  actor: models.User = Depends(require_finance)):
    """Move the bar. Blocked while locked (must be re-approved first)."""
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    bar, released, budget, used_pct = _bar_state(db, p)
    if bar.locked:
        raise HTTPException(409, "bar is locked — needs monitoring + evaluation "
                                 "re-approval before the threshold can change")
    if not (0 < body.threshold_pct <= 100):
        raise HTTPException(422, "threshold must be between 0 and 100")
    bar.threshold_pct = body.threshold_pct
    bar.last_changed_by = actor.username
    log_event(db, "usage_bar.changed", actor.username, actor.role,
              f"Threshold set to {body.threshold_pct:.0f}%", project_id=pid)
    return _bar_out(p, bar, released, budget, used_pct)


# ── re-approval: monitoring and evaluation each clear the lock ──────────────

def _reapprove(db, pid, field, actor):
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    bar = db.query(models.UsageBar).filter_by(project_id=pid).first()
    if not bar or not bar.locked:
        raise HTTPException(409, "bar is not locked")
    setattr(bar, field, True)
    # both sides in → unlock
    if bar.mon_ok and bar.eval_ok:
        bar.locked = False; bar.mon_ok = False; bar.eval_ok = False
        log_event(db, "usage_bar.unlocked", actor.username, actor.role,
                  "Both divisions re-approved — bar unlocked", project_id=pid, commit=False)
    log_event(db, "usage_bar.reapproved", actor.username, actor.role,
              f"{actor.role} re-approved the usage bar", project_id=pid)
    return {"project_id": pid, "locked": bar.locked,
            "mon_ok": bar.mon_ok, "eval_ok": bar.eval_ok}


@approve_router.post("/{pid}/monitoring-approve", dependencies=[Depends(require_monitoring)])
def mon_approve(pid: int, db: Session = Depends(get_db),
                actor: models.User = Depends(require_monitoring)):
    return _reapprove(db, pid, "mon_ok", actor)


@approve_router.post("/{pid}/evaluation-approve", dependencies=[Depends(require_evaluation)])
def eval_approve(pid: int, db: Session = Depends(get_db),
                 actor: models.User = Depends(require_evaluation)):
    return _reapprove(db, pid, "eval_ok", actor)


# ═══════════════════════════════════════════════════════════════════════════
# PHASED + CATEGORISED FUNDING  and  EXCEL SPENDING INGESTION
#
# The applicant divides a project's funding into phases (Ph1, Ph2, ...), then
# splits each phase across categories (HR, Tech, Hardware, ...). They then
# upload a spending-detail Excel sheet; the system parses it, maps each row to a
# phase + category, shows where/when the money went, and logs it to the
# timeline. Finance and the board can read all of this; the owner can edit their
# own project's plan and upload spend.
# ═══════════════════════════════════════════════════════════════════════════

_any_role = require_roles(*models.ALL_ROLES)
_STAFF = (models.ROLE_FINANCE, models.ROLE_EVALUATION, models.ROLE_MONITORING,
          models.ROLE_BOARD, models.ROLE_SUPER_ADMIN, models.ROLE_AUDITOR)
SAFE_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"


def _safe(name):
    base = os.path.basename(name or "file")
    return "".join(c if c in SAFE_CHARS else "_" for c in base)[:120]


def _owner_or_staff(project, user):
    return user.role in _STAFF or project.owner_user_id == user.id


def _spent_for_category(db, category_id):
    return db.query(func.coalesce(func.sum(models.SpendingRecord.amount), 0.0))\
             .filter_by(category_id=category_id).scalar() or 0.0


def _spent_for_phase(db, phase_id):
    return db.query(func.coalesce(func.sum(models.SpendingRecord.amount), 0.0))\
             .filter_by(phase_id=phase_id).scalar() or 0.0


def _plan_out(db, project):
    """Full phased/categorised plan with planned vs actual at every level."""
    phases = (db.query(models.Phase).filter_by(project_id=project.id)
              .order_by(models.Phase.ordinal.asc(), models.Phase.id.asc()).all())
    out_phases = []
    total_planned = total_spent = 0.0
    for ph in phases:
        cats = db.query(models.PhaseCategory).filter_by(phase_id=ph.id).all()
        cat_out = []
        ph_spent = 0.0
        for c in cats:
            spent = _spent_for_category(db, c.id)
            ph_spent += spent
            cat_out.append({
                "id": c.id, "name": c.name, "planned_amount": c.planned_amount,
                "spent": round(spent, 2),
                "remaining": round((c.planned_amount or 0) - spent, 2),
                "used_pct": round((spent / c.planned_amount * 100.0) if c.planned_amount else 0.0, 1),
            })
        # spend not matched to any category still counts against the phase
        ph_spent = _spent_for_phase(db, ph.id)
        planned = ph.planned_amount or sum(c.planned_amount or 0 for c in cats)
        total_planned += planned
        total_spent += ph_spent
        out_phases.append({
            "id": ph.id, "name": ph.name, "ordinal": ph.ordinal,
            "planned_amount": planned, "spent": round(ph_spent, 2),
            "remaining": round(planned - ph_spent, 2),
            "used_pct": round((ph_spent / planned * 100.0) if planned else 0.0, 1),
            "start_date": str(ph.start_date) if ph.start_date else None,
            "end_date": str(ph.end_date) if ph.end_date else None,
            "categories": cat_out,
        })
    return {
        "project_id": project.id, "code": project.code, "name": project.name,
        "total_budget": project.total_budget or 0.0,
        "total_planned": round(total_planned, 2),
        "total_spent": round(total_spent, 2),
        "unallocated": round((project.total_budget or 0) - total_planned, 2),
        "phases": out_phases,
    }


@plan_router.get("/project/{pid}")
def get_plan(pid: int, db: Session = Depends(get_db), user: models.User = Depends(_any_role)):
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    if not _owner_or_staff(project, user):
        raise HTTPException(403, "not your project")
    return _plan_out(db, project)


class PhaseBody(BaseModel):
    name: str
    planned_amount: float = 0.0
    ordinal: int | None = None
    start_date: str | None = None
    end_date: str | None = None


@plan_router.post("/project/{pid}/phase")
def add_phase(pid: int, body: PhaseBody, db: Session = Depends(get_db),
              user: models.User = Depends(_any_role)):
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    if not _owner_or_staff(project, user):
        raise HTTPException(403, "not your project")
    n = db.query(models.Phase).filter_by(project_id=pid).count()
    ph = models.Phase(
        project_id=pid, name=body.name, planned_amount=body.planned_amount,
        ordinal=body.ordinal if body.ordinal is not None else n + 1,
        defined_by=user.username,
        start_date=dt.date.fromisoformat(body.start_date) if body.start_date else None,
        end_date=dt.date.fromisoformat(body.end_date) if body.end_date else None)
    db.add(ph); db.flush()
    log_event(db, "phase.added", user.username, user.role,
              f"Funding phase '{body.name}' added ({body.planned_amount:g})", project_id=pid)
    return _plan_out(db, project)


class CategoryBody(BaseModel):
    name: str
    planned_amount: float = 0.0


@plan_router.post("/phase/{phase_id}/category")
def add_category(phase_id: int, body: CategoryBody, db: Session = Depends(get_db),
                 user: models.User = Depends(_any_role)):
    ph = db.get(models.Phase, phase_id)
    if not ph:
        raise HTTPException(404, "phase not found")
    project = db.get(models.Project, ph.project_id)
    if not _owner_or_staff(project, user):
        raise HTTPException(403, "not your project")
    c = models.PhaseCategory(phase_id=phase_id, project_id=ph.project_id,
                             name=body.name, planned_amount=body.planned_amount)
    db.add(c); db.flush()
    log_event(db, "category.added", user.username, user.role,
              f"Category '{body.name}' added to {ph.name} ({body.planned_amount:g})",
              project_id=ph.project_id)
    return _plan_out(db, project)


@plan_router.delete("/phase/{phase_id}")
def delete_phase(phase_id: int, db: Session = Depends(get_db),
                 user: models.User = Depends(_any_role)):
    ph = db.get(models.Phase, phase_id)
    if not ph:
        raise HTTPException(404, "phase not found")
    project = db.get(models.Project, ph.project_id)
    if not _owner_or_staff(project, user):
        raise HTTPException(403, "not your project")
    db.query(models.PhaseCategory).filter_by(phase_id=phase_id).delete()
    # detach spend rows rather than delete them (keep the audit trail)
    db.query(models.SpendingRecord).filter_by(phase_id=phase_id)\
      .update({"phase_id": None, "category_id": None})
    db.delete(ph); db.commit()
    return _plan_out(db, project)


@plan_router.get("/project/{pid}/spending")
def list_spending(pid: int, db: Session = Depends(get_db), user: models.User = Depends(_any_role)):
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    if not _owner_or_staff(project, user):
        raise HTTPException(403, "not your project")
    rows = (db.query(models.SpendingRecord).filter_by(project_id=pid)
            .order_by(models.SpendingRecord.spent_on.asc().nullslast(),
                      models.SpendingRecord.id.asc()).all())
    return [{
        "id": s.id, "phase_name": s.phase_name, "category_name": s.category_name,
        "phase_id": s.phase_id, "category_id": s.category_id,
        "description": s.description, "vendor": s.vendor, "amount": s.amount,
        "spent_on": str(s.spent_on) if s.spent_on else None,
        "row_ref": s.row_ref, "source_file": s.source_file,
        "uploaded_by": s.uploaded_by, "created_at": str(s.created_at),
    } for s in rows]


def _match_phase_category(db, pid, phase_name, category_name):
    """Best-effort map a parsed row's phase/category labels to existing rows."""
    pnorm = "".join(ch for ch in (phase_name or "").lower() if ch.isalnum())
    cnorm = "".join(ch for ch in (category_name or "").lower() if ch.isalnum())
    phase = None
    if pnorm:
        for ph in db.query(models.Phase).filter_by(project_id=pid).all():
            if "".join(ch for ch in ph.name.lower() if ch.isalnum()) == pnorm:
                phase = ph
                break
    cat = None
    cat_q = db.query(models.PhaseCategory).filter_by(project_id=pid)
    if phase:
        cat_q = cat_q.filter_by(phase_id=phase.id)
    if cnorm:
        for c in cat_q.all():
            if "".join(ch for ch in c.name.lower() if ch.isalnum()) == cnorm:
                cat = c
                if not phase:
                    phase = db.get(models.Phase, c.phase_id)
                break
    return (phase.id if phase else None), (cat.id if cat else None)


@plan_router.post("/project/{pid}/spending/upload")
async def upload_spending(pid: int, sheet: UploadFile = File(...),
                          db: Session = Depends(get_db),
                          user: models.User = Depends(_any_role)):
    """Upload a spending-detail Excel sheet. The system parses each row, maps it
    to a phase + category, stores it, and writes one timeline event for the
    batch so the audit trail shows where and when the money was used."""
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    if not _owner_or_staff(project, user):
        raise HTTPException(403, "not your project")
    if not (sheet.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(422, "spending sheet must be a .xlsx file")

    data = await sheet.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "file exceeds the 15MB limit")
    sdir = os.path.join(DATA_ROOT, "uploads", project.code, "spending")
    os.makedirs(sdir, exist_ok=True)
    stamp = dt.datetime.utcnow().strftime("%Y%m%d%H%M%S")
    fpath = os.path.join(sdir, f"spend_{stamp}_{_safe(sheet.filename)}")
    with open(fpath, "wb") as fh:
        fh.write(data)
    rel = os.path.relpath(fpath, DATA_ROOT)

    try:
        meta, rows = parse_spending_sheet(fpath)
    except Exception as e:
        raise HTTPException(422, f"couldn't read the spending sheet: {e}")
    if not rows:
        raise HTTPException(422, "no spending rows found in the sheet")

    total = 0.0
    for r in rows:
        phase_id, cat_id = _match_phase_category(db, pid, r["phase_name"], r["category_name"])
        db.add(models.SpendingRecord(
            project_id=pid, phase_id=phase_id, category_id=cat_id,
            phase_name=r["phase_name"], category_name=r["category_name"],
            description=r["description"], vendor=r["vendor"], amount=r["amount"],
            spent_on=r["spent_on"], row_ref=r["row_ref"], source_file=rel,
            uploaded_by=user.username))
        total += r["amount"] or 0.0

    log_event(db, "spending.uploaded", user.username, user.role,
              f"Spending sheet ingested: {len(rows)} rows, {total:g} total",
              project_id=pid, commit=False,
              file=rel, rows=len(rows), total=round(total, 2))
    db.commit()
    return {"ok": True, "ingested": len(rows), "total": round(total, 2),
            "columns": meta.get("columns", []), "plan": _plan_out(db, project)}
