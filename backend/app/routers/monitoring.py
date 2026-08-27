"""Monitoring division: review the periodic progress uploads users submit
during a live project, run the AI flagging (financial anomalies + KPI/schedule
performance), and either dismiss flags or escalate them to Evaluation.

Escalation spine:  open → escalated → (evaluation) meeting_called | confirmed | dismissed
Monitoring dismisses its own flags, or escalates the important ones to Eval.
"""
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..auth import require_monitoring, require_evaluation, require_monitoring_read, get_current_user
from ..database import get_db
from ..engine.audit import audit_submission
from ..engine.rules import load_catalog
from ..engine.performance import assess_project_performance, objective_completion
from ..services import log_event, notify

router = APIRouter(prefix="/api/monitoring", dependencies=[Depends(require_monitoring_read)])


def _upload_out(up, proj, user, flag_count):
    return {"id": up.id, "project_id": up.project_id,
            "project_code": proj.code if proj else None,
            "project_name": proj.name if proj else None,
            "applicant": user.display_name if user else None,
            "period_label": up.period_label, "narrative": up.narrative,
            "status": up.status, "created_at": str(up.created_at),
            "objective_ticks": up.objective_ticks or [],
            "flag_count": flag_count}


@router.get("/queue")
def queue(status: str = "submitted", db: Session = Depends(get_db)):
    q = db.query(models.ProgressUpload)
    if status != "all":
        q = q.filter_by(status=status)
    rows = q.order_by(models.ProgressUpload.created_at.desc()).all()
    if not rows:
        return []
    # Previously 3 queries PER ROW (project, user, flag count) -- this tab is
    # what got stuck on "Loading..." once the stack moved from local SQLite to
    # Postgres over the Docker network, where each extra round trip is real
    # latency. Batch everything into a handful of queries total.
    pids = {u.project_id for u in rows}
    uids = {u.user_id for u in rows if u.user_id}
    projects = {p.id: p for p in db.query(models.Project).filter(models.Project.id.in_(pids)).all()}
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(uids)).all()} if uids else {}
    counts = defaultdict(int)
    upload_ids = [u.id for u in rows]
    for uid, n in (db.query(models.Flag.progress_upload_id, func.count(models.Flag.id))
                     .filter(models.Flag.progress_upload_id.in_(upload_ids))
                     .group_by(models.Flag.progress_upload_id).all()):
        counts[uid] = n
    return [_upload_out(u, projects.get(u.project_id), users.get(u.user_id), counts[u.id]) for u in rows]


@router.post("/uploads/{uid}/run-checks")
def run_checks(uid: int, db: Session = Depends(get_db),
               actor: models.User = Depends(require_monitoring)):
    """Run BOTH engines on this upload: the existing financial audit on the
    bills submission, and the new KPI/performance assessment on the project."""
    up = db.get(models.ProgressUpload, uid)
    if not up:
        raise HTTPException(404, "upload not found")
    project = db.get(models.Project, up.project_id)

    fin_flags = []
    if up.submission_id:
        sub = db.get(models.Submission, up.submission_id)
        if sub:
            audit_submission(db, sub, load_catalog())
            db.commit()
            # attach the financial flags to this upload for the reviewer
            for f in db.query(models.Flag).filter_by(submission_id=sub.id).all():
                if f.progress_upload_id is None:
                    f.progress_upload_id = up.id
                    fin_flags.append(f)
            db.commit()

    perf_flags = assess_project_performance(db, project)
    for f in perf_flags:
        f.progress_upload_id = up.id
    completion = objective_completion(db, project)
    db.commit()

    total = len(fin_flags) + len(perf_flags)
    up.status = "flagged" if total else "reviewed"
    up.reviewed_by = actor.username
    log_event(db, "monitoring.checks_run", actor.username, actor.role,
              f"Ran checks: {total} flag(s) raised", project_id=up.project_id)
    return {"upload_id": uid, "financial_flags": len(fin_flags),
            "performance_flags": len(perf_flags), "completion": completion}


@router.get("/uploads/{uid}/flags")
def upload_flags(uid: int, db: Session = Depends(get_db)):
    rows = db.query(models.Flag).filter_by(progress_upload_id=uid).all()
    return [_flag_out(f) for f in rows]


def _flag_out(f):
    return {"id": f.id, "source": f.source, "detector": f.detector,
            "severity": f.severity, "title": f.title, "explanation": f.explanation,
            "evidence": f.evidence, "status": f.status, "raised_by": f.raised_by,
            "created_at": str(f.created_at)}


class NoteBody(BaseModel):
    note: str = ""


@router.post("/flags/{fid}/escalate")
def escalate(fid: int, body: NoteBody, db: Session = Depends(get_db),
             actor: models.User = Depends(require_monitoring)):
    """Send a flag up to Evaluation as important."""
    import datetime as dt
    f = db.get(models.Flag, fid)
    if not f:
        raise HTTPException(404, "flag not found")
    f.status = "escalated"; f.escalated_by = actor.username
    f.escalated_at = dt.datetime.utcnow()
    if body.note:
        f.review_note = body.note
    for ev in db.query(models.User).filter_by(role=models.ROLE_EVALUATION, is_active=True):
        notify(db, ev.id, "flag.escalated", "Flag escalated by monitoring",
               f"{f.title} (project {f.project_id})", link=f"evaluation:flag:{fid}", commit=False)
    log_event(db, "flag.escalated", actor.username, actor.role,
              f"Escalated: {f.title}", project_id=f.project_id)
    return _flag_out(f)


@router.post("/flags/{fid}/dismiss")
def dismiss(fid: int, body: NoteBody, db: Session = Depends(get_db),
            actor: models.User = Depends(require_monitoring)):
    f = db.get(models.Flag, fid)
    if not f:
        raise HTTPException(404, "flag not found")
    f.status = "dismissed"; f.reviewed_by = actor.username; f.review_note = body.note
    log_event(db, "flag.dismissed", actor.username, actor.role,
              f"Dismissed: {f.title}", project_id=f.project_id)
    return _flag_out(f)


# ── evaluation side of escalations: resolve or call a meeting ────────────────

eval_flags = APIRouter(prefix="/api/eval-flags", dependencies=[Depends(require_evaluation)])


@eval_flags.get("/escalated")
def escalated_flags(db: Session = Depends(get_db)):
    rows = db.query(models.Flag).filter_by(status="escalated").all()
    return [_flag_out(f) for f in rows]


@eval_flags.post("/{fid}/call-meeting")
def call_meeting(fid: int, body: NoteBody, db: Session = Depends(get_db),
                 actor: models.User = Depends(require_evaluation)):
    """Eval deems the flag important → call the user in to present data/proof."""
    f = db.get(models.Flag, fid)
    if not f:
        raise HTTPException(404, "flag not found")
    f.status = "meeting_called"; f.reviewed_by = actor.username; f.review_note = body.note
    project = db.get(models.Project, f.project_id)
    if project and project.owner_user_id:
        notify(db, project.owner_user_id, "flag.meeting",
               "You've been asked to present data",
               f"Regarding: {f.title}. {body.note}",
               link=f"projects:project:{project.id}", email=True, commit=False)
    log_event(db, "flag.meeting_called", actor.username, actor.role,
              f"Meeting called over: {f.title}", project_id=f.project_id)
    return _flag_out(f)


@eval_flags.post("/{fid}/resolve")
def resolve(fid: int, body: NoteBody, db: Session = Depends(get_db),
            actor: models.User = Depends(require_evaluation)):
    f = db.get(models.Flag, fid)
    if not f:
        raise HTTPException(404, "flag not found")
    f.status = "confirmed"; f.reviewed_by = actor.username; f.review_note = body.note
    log_event(db, "flag.confirmed", actor.username, actor.role,
              f"Confirmed: {f.title}", project_id=f.project_id)
    return _flag_out(f)
