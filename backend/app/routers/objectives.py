"""Two-tier goals: Objectives (top) and KPIs (measurable proof under each).

Both the applicant (user) and the evaluation division can define objectives and
KPIs — the `defined_role` records which. KPIs carry the four required
attributes: tangible output, measurable target, time-bound due date, financial
ceiling.
"""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models
from ..auth import get_current_user, require_roles
from ..database import get_db
from ..engine.performance import objective_completion, assess_objective
from ..services import log_event

router = APIRouter(prefix="/api/objectives")

# who may define objectives: the applicant (proposal-scope, their own project)
# and the Evaluation team (project-scope, after the review meeting). Board and
# Finance do not define objectives.
can_define = require_roles(models.ROLE_USER, models.ROLE_EVALUATION,
                          models.ROLE_AUDITOR, models.ROLE_SUPER_ADMIN)


def _owns_or_staff(db, project, user):
    if user.role in (models.ROLE_EVALUATION, models.ROLE_AUDITOR, models.ROLE_SUPER_ADMIN,
                     models.ROLE_MONITORING, models.ROLE_BOARD, models.ROLE_FINANCE):
        return True
    return project.owner_user_id == user.id


def _kpi_out(k):
    prog = (k.current_value / k.target_value * 100.0) if k.target_value else 0.0
    return {"id": k.id, "objective_id": k.objective_id, "name": k.name,
            "tangible_output": k.tangible_output, "unit": k.unit,
            "target_value": k.target_value, "current_value": k.current_value,
            "progress_pct": round(prog, 1),
            "due_date": str(k.due_date) if k.due_date else None,
            "budget_ceiling": k.budget_ceiling, "spent_to_date": k.spent_to_date,
            "status": k.status, "defined_by": k.defined_by, "defined_role": k.defined_role}


def _obj_out(db, o):
    kpis = db.query(models.KPI).filter_by(objective_id=o.id).all()
    return {"id": o.id, "title": o.title, "description": o.description,
            "status": o.status, "defined_by": o.defined_by, "defined_role": o.defined_role,
            "scope": o.scope,
            "start_date": str(o.start_date) if o.start_date else None,
            "due_date": str(o.due_date) if o.due_date else None,
            "progress_pct": o.progress_pct or 0.0,
            "flagged": bool(o.flagged), "flag_reason": o.flag_reason,
            "completed_at": str(o.completed_at) if o.completed_at else None,
            "kpis": [_kpi_out(k) for k in kpis]}


@router.get("/project/{pid}")
def list_for_project(pid: int, db: Session = Depends(get_db),
                     user: models.User = Depends(require_roles(*models.ALL_ROLES))):
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    if not _owns_or_staff(db, project, user):
        raise HTTPException(403, "not your project")
    objs = db.query(models.Objective).filter_by(project_id=pid).all()
    summary = objective_completion(db, project)
    return {"objectives": [_obj_out(db, o) for o in objs], "completion": summary}


class ObjectiveBody(BaseModel):
    title: str
    description: str = ""
    start_date: str | None = None
    due_date: str | None = None                # the objective's timeline target
    scope: str | None = None                   # proposal | project (defaults by role)


@router.post("/project/{pid}")
def add_objective(pid: int, body: ObjectiveBody, db: Session = Depends(get_db),
                  user: models.User = Depends(can_define)):
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    if not _owns_or_staff(db, project, user):
        raise HTTPException(403, "not your project")
    # scope defaults: applicants define proposal-scope goals, the board defines
    # project-scope goals on the projects tab.
    scope = body.scope or ("proposal" if user.role == models.ROLE_USER else "project")
    o = models.Objective(
        project_id=pid, title=body.title, description=body.description,
        defined_by=user.username, defined_role=user.role, scope=scope, status="pending",
        start_date=dt.date.fromisoformat(body.start_date) if body.start_date else None,
        due_date=dt.date.fromisoformat(body.due_date) if body.due_date else None)
    db.add(o); db.flush()
    log_event(db, "objective.added", user.username, user.role,
              f"Objective added ({scope}): {body.title}"
              + (f" · due {o.due_date}" if o.due_date else ""),
              project_id=pid)
    return _obj_out(db, o)


class ProgressBody(BaseModel):
    progress_pct: float
    note: str = ""


@router.post("/{objective_id}/progress")
def report_progress(objective_id: int, body: ProgressBody, db: Session = Depends(get_db),
                    user: models.User = Depends(require_roles(*models.ALL_ROLES))):
    """Record a progress update against one objective. The applicant owner or
    any staff member may report; each note is kept for the detail history and
    the timeline flag is re-evaluated immediately."""
    o = db.get(models.Objective, objective_id)
    if not o:
        raise HTTPException(404, "objective not found")
    project = db.get(models.Project, o.project_id)
    if not _owns_or_staff(db, project, user):
        raise HTTPException(403, "not your project")
    pct = max(0.0, min(100.0, float(body.progress_pct)))
    o.progress_pct = pct
    db.add(models.ObjectiveProgress(objective_id=o.id, progress_pct=pct, note=body.note,
                                    reported_by=user.username, reported_role=user.role))
    if pct >= 100 and o.status != "complete":
        o.status = "complete"; o.completed_at = dt.datetime.utcnow()
        o.flagged = False; o.flag_reason = None
    elif pct > 0 and o.status == "pending":
        o.status = "in_progress"
    # re-evaluate the timeline flag right away
    flagged, reason = assess_objective(o)
    o.flagged = flagged; o.flag_reason = reason
    if flagged and not o.flagged_at:
        o.flagged_at = dt.datetime.utcnow()
    log_event(db, "objective.progress", user.username, user.role,
              f"Objective '{o.title}' → {pct:.0f}%" + (f" — {body.note}" if body.note else ""),
              project_id=o.project_id, commit=False)
    db.commit()
    return _obj_detail(db, o)


def _obj_detail(db, o):
    notes = (db.query(models.ObjectiveProgress).filter_by(objective_id=o.id)
             .order_by(models.ObjectiveProgress.created_at.asc()).all())
    d = _obj_out(db, o)
    d["progress_history"] = [
        {"progress_pct": n.progress_pct, "note": n.note, "reported_by": n.reported_by,
         "reported_role": n.reported_role, "created_at": str(n.created_at)} for n in notes]
    d["flagged_at"] = str(o.flagged_at) if o.flagged_at else None
    return d


@router.get("/{objective_id}/detail")
def objective_detail(objective_id: int, db: Session = Depends(get_db),
                     user: models.User = Depends(require_roles(*models.ALL_ROLES))):
    """Full progress history + the reason the objective was flagged. Backs the
    click-through on a red objective."""
    o = db.get(models.Objective, objective_id)
    if not o:
        raise HTTPException(404, "objective not found")
    project = db.get(models.Project, o.project_id)
    if not _owns_or_staff(db, project, user):
        raise HTTPException(403, "not your project")
    # keep the flag fresh when opened
    flagged, reason = assess_objective(o)
    o.flagged = flagged; o.flag_reason = reason; db.commit()
    return _obj_detail(db, o)


class KPIBody(BaseModel):
    name: str
    tangible_output: str
    unit: str = ""
    target_value: float
    due_date: str | None = None
    budget_ceiling: float | None = None


@router.post("/{objective_id}/kpi")
def add_kpi(objective_id: int, body: KPIBody, db: Session = Depends(get_db),
            user: models.User = Depends(can_define)):
    o = db.get(models.Objective, objective_id)
    if not o:
        raise HTTPException(404, "objective not found")
    project = db.get(models.Project, o.project_id)
    if not _owns_or_staff(db, project, user):
        raise HTTPException(403, "not your project")
    k = models.KPI(objective_id=objective_id, project_id=o.project_id, name=body.name,
                  tangible_output=body.tangible_output, unit=body.unit,
                  target_value=body.target_value,
                  due_date=dt.date.fromisoformat(body.due_date) if body.due_date else None,
                  budget_ceiling=body.budget_ceiling,
                  defined_by=user.username, defined_role=user.role, status="on_track")
    db.add(k); db.flush()
    log_event(db, "kpi.added", user.username, user.role,
              f"KPI added under '{o.title}': {body.name}", project_id=o.project_id)
    return _kpi_out(k)
