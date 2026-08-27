"""Shared endpoints: project timeline, per-user notifications, board oversight
(read-only across the org, may raise flags), and contact info storage.
"""
import datetime as dt
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models
from ..auth import (require_roles, require_staff, require_board, get_current_user)
from ..database import get_db
from ..services import log_event, notify

timeline_router = APIRouter(prefix="/api/timeline")
notif_router = APIRouter(prefix="/api/notifications")
board_router = APIRouter(prefix="/api/board", dependencies=[Depends(require_board)])
contact_router = APIRouter(prefix="/api/contact")
# any staff role may read the shared projects list (board, finance, monitoring,
# evaluation, super-admin). Used by the Projects tab, which every division has.
projects_router = APIRouter(prefix="/api/projects-overview",
                            dependencies=[Depends(require_staff)])


@projects_router.get("")
def projects_overview(flagged_only: bool = False, db: Session = Depends(get_db)):
    """All projects with their open-flag count. `flagged_only=true` returns only
    projects that currently have at least one open flag.

    Was previously 2 COUNT queries per project (2N+1 total) -- fine on local
    SQLite, but slow once this runs against Postgres over a Docker network
    where every round trip costs real latency. One grouped query instead."""
    counts = defaultdict(lambda: {"open": 0, "escalated": 0})
    rows = (db.query(models.Flag.project_id, models.Flag.status, func.count(models.Flag.id))
              .filter(models.Flag.status.in_(("open", "escalated")))
              .group_by(models.Flag.project_id, models.Flag.status).all())
    for pid, status, n in rows:
        counts[pid]["open" if status == "open" else "escalated"] = n

    out = []
    for p in db.query(models.Project).all():
        c = counts[p.id]
        if flagged_only and (c["open"] + c["escalated"]) == 0:
            continue
        out.append({"id": p.id, "code": p.code, "name": p.name, "status": p.status,
                    "total_budget": p.total_budget,
                    "open_flags": c["open"], "escalated_flags": c["escalated"]})
    # most-flagged first so problems surface at the top
    out.sort(key=lambda r: (r["open_flags"] + r["escalated_flags"]), reverse=True)
    return {"projects": out}

any_role = require_roles(*models.ALL_ROLES)


# ── timeline ────────────────────────────────────────────────────────────────

@timeline_router.get("/project/{pid}")
def project_timeline(pid: int, db: Session = Depends(get_db),
                     user: models.User = Depends(any_role)):
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    # applicants can only see their own project's timeline
    if user.role == models.ROLE_USER and project.owner_user_id != user.id:
        raise HTTPException(403, "not your project")
    rows = (db.query(models.TimelineEvent).filter_by(project_id=pid)
            .order_by(models.TimelineEvent.created_at.asc()).all())
    return [{"id": e.id, "kind": e.kind, "actor": e.actor, "actor_role": e.actor_role,
             "summary": e.summary, "detail": e.detail,
             "created_at": str(e.created_at)} for e in rows]


@timeline_router.get("/project/{pid}/flags")
def project_flags(pid: int, db: Session = Depends(get_db),
                  user: models.User = Depends(any_role)):
    """All flags raised on a project over its lifetime. Staff and the board see
    everything; the applicant owner sees their own project's flags."""
    project = db.get(models.Project, pid)
    if not project:
        raise HTTPException(404, "project not found")
    if user.role == models.ROLE_USER and project.owner_user_id != user.id:
        raise HTTPException(403, "not your project")
    rows = (db.query(models.Flag).filter_by(project_id=pid)
            .order_by(models.Flag.created_at.desc()).all())
    return [{"id": f.id, "source": f.source, "detector": f.detector,
             "severity": f.severity, "title": f.title, "explanation": f.explanation,
             "status": f.status, "raised_by": f.raised_by,
             "created_at": str(f.created_at)} for f in rows]

@notif_router.get("")
def my_notifications(unread_only: bool = False, db: Session = Depends(get_db),
                     user: models.User = Depends(any_role)):
    q = db.query(models.Notification).filter_by(user_id=user.id)
    if unread_only:
        q = q.filter_by(read=False)
    rows = q.order_by(models.Notification.created_at.desc()).limit(100).all()
    return [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body,
             "link": n.link, "read": n.read, "created_at": str(n.created_at)} for n in rows]


@notif_router.get("/unread-count")
def unread_count(db: Session = Depends(get_db), user: models.User = Depends(any_role)):
    n = db.query(models.Notification).filter_by(user_id=user.id, read=False).count()
    return {"unread": n}


@notif_router.post("/{nid}/read")
def mark_read(nid: int, db: Session = Depends(get_db), user: models.User = Depends(any_role)):
    n = db.get(models.Notification, nid)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "notification not found")
    n.read = True; db.commit()
    return {"ok": True}


@notif_router.post("/read-all")
def mark_all_read(db: Session = Depends(get_db), user: models.User = Depends(any_role)):
    db.query(models.Notification).filter_by(user_id=user.id, read=False)\
      .update({"read": True})
    db.commit()
    return {"ok": True}


# ── board oversight (read-only, may raise flags) ────────────────────────────

@board_router.get("/overview")
def board_overview(db: Session = Depends(get_db)):
    projects = db.query(models.Project).all()
    out = []
    for p in projects:
        flags = db.query(models.Flag).filter_by(project_id=p.id, status="open").count()
        out.append({"id": p.id, "code": p.code, "name": p.name, "status": p.status,
                    "total_budget": p.total_budget, "open_flags": flags})
    pending = db.query(models.Proposal).filter(
        models.Proposal.status.in_(["submitted", "under_review", "meeting_scheduled"])).count()
    return {"projects": out, "pending_proposals": pending,
            "open_bids": db.query(models.Bid).filter_by(status="open").count()}


class BoardFlagBody(BaseModel):
    project_id: int
    title: str
    explanation: str = ""
    severity: str = "medium"


@board_router.post("/flag")
def board_flag(body: BoardFlagBody, db: Session = Depends(get_db),
               actor: models.User = Depends(require_board)):
    """The board can't change things (yet) but can raise a flag for the
    divisions to act on."""
    p = db.get(models.Project, body.project_id)
    if not p:
        raise HTTPException(404, "project not found")
    f = models.Flag(project_id=body.project_id, source="board", detector="board_raised",
                   severity=body.severity, title=body.title, explanation=body.explanation,
                   status="escalated", raised_by=actor.username)
    db.add(f); db.flush()
    for ev in db.query(models.User).filter_by(role=models.ROLE_EVALUATION, is_active=True):
        notify(db, ev.id, "flag.board", "Board raised a flag",
               f"{body.title} (project {p.code})", link=f"evaluation:flag:{f.id}", commit=False)
    log_event(db, "flag.board_raised", actor.username, actor.role,
              f"Board flag: {body.title}", project_id=body.project_id)
    return {"id": f.id, "status": f.status}


# ── contact info ─────────────────────────────────────────────────────────────

class ContactBody(BaseModel):
    organization: str = ""
    phone: str = ""
    address: str = ""
    website: str = ""
    extra: dict = {}


@contact_router.get("")
def get_contact(db: Session = Depends(get_db), user: models.User = Depends(any_role)):
    c = db.query(models.Contact).filter_by(user_id=user.id).first()
    if not c:
        return {"organization": "", "phone": "", "address": "", "website": "", "extra": {}}
    return {"organization": c.organization, "phone": c.phone, "address": c.address,
            "website": c.website, "extra": c.extra}


@contact_router.put("")
def save_contact(body: ContactBody, db: Session = Depends(get_db),
                 user: models.User = Depends(any_role)):
    c = db.query(models.Contact).filter_by(user_id=user.id).first()
    if not c:
        c = models.Contact(user_id=user.id); db.add(c)
    c.organization = body.organization; c.phone = body.phone
    c.address = body.address; c.website = body.website; c.extra = body.extra
    c.updated_at = dt.datetime.utcnow()
    db.commit()
    return {"ok": True}
