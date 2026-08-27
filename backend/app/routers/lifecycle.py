"""The approval spine: proposals & bids → evaluation review → meeting → final
decision → project creation. Plus the user-facing side of submitting.

Zones:
  /api/proposals/*   — user submits & tracks their own proposals/bid offers
  /api/bids/*        — board posts open calls; users list & offer against them
  /api/eval/*        — evaluation division reviews, schedules meetings, decides
"""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models
from ..auth import (get_current_user, require_evaluation, require_board,
                    require_evaluation_read, require_roles, log_action)
from ..database import get_db
from ..services import log_event, notify, notify_all_users
from ..mailer import send_mail

user_router = APIRouter(prefix="/api/proposals")
bid_router = APIRouter(prefix="/api/bids")
eval_router = APIRouter(prefix="/api/eval", dependencies=[Depends(require_evaluation_read)])

portal_access = require_roles(*models.ALL_ROLES)


# ── helpers ───────────────────────────────────────────────────────────────

def _proposal_out(p):
    return {"id": p.id, "kind": p.kind, "bid_id": p.bid_id, "title": p.title,
            "summary": p.summary, "requested_budget": p.requested_budget,
            "status": p.status, "decision_note": p.decision_note,
            "meeting_at": str(p.meeting_at) if p.meeting_at else None,
            "meeting_location": p.meeting_location,
            "meeting_outcome": p.meeting_outcome,
            "resulting_project_id": p.resulting_project_id,
            "created_at": str(p.created_at)}


# ── user: submit & track proposals ──────────────────────────────────────────

class ProposalObjectiveIn(BaseModel):
    title: str
    description: str = ""
    due_date: str | None = None          # the applicant's target completion date


class ProposalBody(BaseModel):
    title: str
    summary: str = ""
    requested_budget: float | None = None
    bid_id: int | None = None            # set => this is a bid offer
    form_data: dict = {}
    # applicant defines objectives + their timelines right on the proposal
    objectives: list[ProposalObjectiveIn] = []


@user_router.post("")
def submit_proposal(body: ProposalBody, db: Session = Depends(get_db),
                    user: models.User = Depends(portal_access)):
    kind = "bid_offer" if body.bid_id else "proposal"
    if body.bid_id:
        bid = db.get(models.Bid, body.bid_id)
        if not bid or bid.status != "open":
            raise HTTPException(404, "bid not found or closed")
    p = models.Proposal(kind=kind, bid_id=body.bid_id, user_id=user.id,
                        title=body.title, summary=body.summary,
                        requested_budget=body.requested_budget,
                        form_data=body.form_data, status="submitted",
                        proposal_objectives=[o.model_dump() for o in body.objectives])
    db.add(p); db.flush()
    log_event(db, "proposal.submitted", user.username, user.role,
              f"{kind.replace('_',' ')} submitted: {body.title}", proposal_id=p.id,
              commit=False)
    # notify the evaluation division
    for ev in db.query(models.User).filter_by(role=models.ROLE_EVALUATION, is_active=True):
        notify(db, ev.id, "proposal.new", "New proposal to review",
               f"{user.display_name} submitted: {body.title}",
               link=f"evaluation:proposal:{p.id}", commit=False)
    db.commit()
    return _proposal_out(p)


@user_router.get("/mine")
def my_proposals(db: Session = Depends(get_db), user: models.User = Depends(portal_access)):
    rows = (db.query(models.Proposal).filter_by(user_id=user.id)
            .order_by(models.Proposal.created_at.desc()).all())
    return [_proposal_out(p) for p in rows]


# ── bids: board posts, everyone sees ────────────────────────────────────────

class BidBody(BaseModel):
    title: str
    summary: str = ""
    budget_ceiling: float | None = None
    deadline: str | None = None


@bid_router.post("", dependencies=[Depends(require_board)])
def post_bid(body: BidBody, db: Session = Depends(get_db),
             actor: models.User = Depends(get_current_user)):
    bid = models.Bid(title=body.title, summary=body.summary,
                     budget_ceiling=body.budget_ceiling,
                     deadline=dt.date.fromisoformat(body.deadline) if body.deadline else None,
                     posted_by=actor.username, status="open")
    db.add(bid); db.flush()
    log_event(db, "bid.posted", actor.username, actor.role,
              f"Open bid posted: {body.title}", commit=False)
    # every applicant gets notified a new bid is available
    notify_all_users(db, "bid.new", "New bid opportunity available", body.title,
                     link=f"proposals:bid:{bid.id}", email=True)
    log_action(db, actor.username, "bid.post", body.title)
    return {"id": bid.id, "title": bid.title, "status": bid.status}


@bid_router.get("")
def list_bids(status: str = "open", db: Session = Depends(get_db),
              user: models.User = Depends(portal_access)):
    q = db.query(models.Bid)
    if status != "all":
        q = q.filter_by(status=status)
    rows = q.order_by(models.Bid.created_at.desc()).all()
    return [{"id": b.id, "title": b.title, "summary": b.summary,
             "budget_ceiling": b.budget_ceiling,
             "deadline": str(b.deadline) if b.deadline else None,
             "status": b.status, "posted_by": b.posted_by,
             "created_at": str(b.created_at)} for b in rows]


# friendly approval-stage label for an offer/proposal's raw status
_STAGE_LABELS = {
    "submitted": "Awaiting evaluation review",
    "under_review": "Under evaluation review",
    "meeting_scheduled": "Evaluation meeting scheduled",
    "meeting_done": "Awaiting evaluation decision",
    "approved": "Approved — project created",
    "rejected": "Rejected",
}


def _stage_label(status):
    return _STAGE_LABELS.get(status, status.replace("_", " ").title())


@bid_router.get("/offers", dependencies=[Depends(require_board)])
def bid_offers(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Board view: every bid this board posted, with the offers submitted against
    it and each offer's current approval stage. Lets the Board Head track where
    an applicant's offer sits in the evaluation → meeting → decision spine."""
    bids = db.query(models.Bid).order_by(models.Bid.created_at.desc()).all()
    out = []
    for b in bids:
        offers = (db.query(models.Proposal).filter_by(bid_id=b.id)
                  .order_by(models.Proposal.created_at.desc()).all())
        offer_rows = []
        for o in offers:
            u = db.get(models.User, o.user_id)
            offer_rows.append({
                "id": o.id, "title": o.title, "summary": o.summary,
                "requested_budget": o.requested_budget,
                "status": o.status, "stage": _stage_label(o.status),
                "applicant": u.display_name if u else None,
                "meeting_at": str(o.meeting_at) if o.meeting_at else None,
                "resulting_project_id": o.resulting_project_id,
                "created_at": str(o.created_at),
            })
        out.append({
            "id": b.id, "title": b.title, "summary": b.summary,
            "budget_ceiling": b.budget_ceiling,
            "deadline": str(b.deadline) if b.deadline else None,
            "status": b.status, "posted_by": b.posted_by,
            "offer_count": len(offer_rows), "offers": offer_rows,
        })
    return out


# ── evaluation: review queue, meetings, decisions ───────────────────────────

@eval_router.get("/queue")
def review_queue(status: str = "submitted", db: Session = Depends(get_db)):
    q = db.query(models.Proposal)
    if status != "all":
        q = q.filter(models.Proposal.status == status)
    rows = q.order_by(models.Proposal.created_at.desc()).all()
    # One query for all applicants instead of a db.get() per proposal row --
    # the per-row version is what made this queue slow to load once the app
    # moved from local SQLite to Postgres over the Docker network.
    user_ids = {p.user_id for p in rows if p.user_id}
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(user_ids)).all()} if user_ids else {}
    out = []
    for p in rows:
        u = users.get(p.user_id)
        d = _proposal_out(p)
        d["applicant"] = u.display_name if u else None
        d["applicant_email"] = u.email if u else None
        out.append(d)
    return out


class ReviewBody(BaseModel):
    note: str = ""


@eval_router.post("/{pid}/start-review")
def start_review(pid: int, db: Session = Depends(get_db),
                 actor: models.User = Depends(require_evaluation)):
    p = _get_pending(db, pid)
    p.status = "under_review"; p.reviewed_by = actor.username
    log_event(db, "proposal.under_review", actor.username, actor.role,
              "Evaluation started review", proposal_id=p.id, project_id=None)
    return _proposal_out(p)


class MeetingBody(BaseModel):
    meeting_at: str                      # ISO datetime
    location: str


@eval_router.post("/{pid}/schedule-meeting")
def schedule_meeting(pid: int, body: MeetingBody, db: Session = Depends(get_db),
                     actor: models.User = Depends(require_evaluation)):
    """Approve-to-meet: schedules the physical presentation and emails the
    applicant an appointment."""
    p = db.get(models.Proposal, pid)
    if not p:
        raise HTTPException(404, "proposal not found")
    p.meeting_at = dt.datetime.fromisoformat(body.meeting_at)
    p.meeting_location = body.location
    p.status = "meeting_scheduled"
    db.flush()
    u = db.get(models.User, p.user_id)
    if u and u.email:
        send_mail(db, u.email, "Meeting appointment — your proposal",
                  f"Dear {u.display_name},\n\nYour proposal '{p.title}' has passed initial "
                  f"review. Please attend a presentation meeting:\n\n"
                  f"  When: {p.meeting_at:%Y-%m-%d %H:%M}\n  Where: {body.location}\n\n"
                  f"Please bring your supporting material.\n\n— Evaluation Division")
    if u:
        notify(db, u.id, "meeting.scheduled", "Meeting scheduled for your proposal",
               f"{p.title}: {p.meeting_at:%Y-%m-%d %H:%M} at {body.location}",
               link=f"proposals:proposal:{p.id}", commit=False)
    log_event(db, "proposal.meeting_scheduled", actor.username, actor.role,
              f"Meeting set for {p.meeting_at:%Y-%m-%d %H:%M}", proposal_id=p.id)
    return _proposal_out(p)


class DecisionBody(BaseModel):
    approve: bool
    note: str = ""
    meeting_outcome: str = ""
    # project fields to create on approval
    code: str | None = None
    sector: str = "general"
    program: str = "general"
    total_budget: float | None = None
    start_date: str | None = None
    end_date: str | None = None


@eval_router.post("/{pid}/decide")
def decide(pid: int, body: DecisionBody, db: Session = Depends(get_db),
           actor: models.User = Depends(require_evaluation)):
    """Final decision after the meeting. On approve, a Project is created and
    handed to Finance for disbursement."""
    p = db.get(models.Proposal, pid)
    if not p:
        raise HTTPException(404, "proposal not found")
    if p.status in ("approved", "rejected"):
        raise HTTPException(409, f"proposal already {p.status}")

    p.meeting_outcome = body.meeting_outcome or p.meeting_outcome
    p.decision_note = body.note
    p.reviewed_by = actor.username
    p.reviewed_at = dt.datetime.utcnow()
    u = db.get(models.User, p.user_id)

    if not body.approve:
        p.status = "rejected"
        log_event(db, "proposal.rejected", actor.username, actor.role,
                  "Proposal rejected", proposal_id=p.id, note=body.note)
        if u:
            notify(db, u.id, "proposal.rejected", "Proposal decision",
                   f"'{p.title}' was not approved. {body.note}",
                   link=f"proposals:proposal:{p.id}", email=True, commit=False)
        db.commit()
        return _proposal_out(p)

    # approved → create the project
    code = body.code or f"PRJ-{p.id:04d}"
    project = models.Project(
        code=code, name=p.title, sector=body.sector, program=body.program,
        total_budget=body.total_budget or p.requested_budget or 0.0,
        start_date=dt.date.fromisoformat(body.start_date) if body.start_date else dt.date.today(),
        end_date=dt.date.fromisoformat(body.end_date) if body.end_date else None,
        status="active", owner_user_id=p.user_id, origin_proposal_id=p.id)
    db.add(project); db.flush()
    # every project gets a movable usage bar (default 80%, finance can change)
    db.add(models.UsageBar(project_id=project.id, threshold_pct=80.0))
    # carry the applicant's proposal objectives (with their timelines) into the
    # live project as real, trackable objectives (scope='proposal').
    for od in (p.proposal_objectives or []):
        due = od.get("due_date")
        db.add(models.Objective(
            project_id=project.id, title=od.get("title", "Objective"),
            description=od.get("description", ""),
            defined_by=u.username if u else "applicant", defined_role=models.ROLE_USER,
            scope="proposal", status="pending",
            due_date=dt.date.fromisoformat(due) if due else None))
    p.status = "approved"; p.resulting_project_id = project.id
    if p.bid_id:
        bid = db.get(models.Bid, p.bid_id)
        if bid:
            bid.status = "awarded"

    log_event(db, "proposal.approved", actor.username, actor.role,
              f"Approved → project {code} created", proposal_id=p.id,
              project_id=project.id, commit=False)
    log_event(db, "project.created", actor.username, actor.role,
              f"Project {code} created from proposal", project_id=project.id, commit=False)
    # notify applicant + finance division
    if u:
        notify(db, u.id, "proposal.approved", "Your proposal was approved!",
               f"'{p.title}' is now project {code}.",
               link=f"projects:project:{project.id}", email=True, commit=False)
    for fin in db.query(models.User).filter_by(role=models.ROLE_FINANCE, is_active=True):
        notify(db, fin.id, "project.new", "New project for disbursement",
               f"{code}: {p.title}", link=f"finance:project:{project.id}", commit=False)
    db.commit()
    log_action(db, actor.username, "proposal.approve", code)
    return _proposal_out(p)


def _get_pending(db, pid):
    p = db.get(models.Proposal, pid)
    if not p:
        raise HTTPException(404, "proposal not found")
    return p
