"""Cross-cutting helpers used by every router: the project timeline log and the
per-user notification system (in-app + optional email)."""
from . import models
from .mailer import send_mail


def log_event(db, kind, actor, actor_role, summary, project_id=None,
              proposal_id=None, commit=True, **detail):
    """Append one entry to the project timeline. This is the 'who did what,
    when, with what note' record the requirement asks for."""
    ev = models.TimelineEvent(
        kind=kind, actor=actor, actor_role=actor_role, summary=summary,
        project_id=project_id, proposal_id=proposal_id, detail=detail)
    db.add(ev)
    if commit:
        db.commit()
    return ev


def notify(db, user_id, kind, title, body="", link="", email=False, commit=True):
    """Create an in-app notification for a user, optionally emailing it too."""
    n = models.Notification(user_id=user_id, kind=kind, title=title, body=body, link=link)
    db.add(n)
    db.flush()
    if email:
        user = db.get(models.User, user_id)
        if user and user.email:
            res = send_mail(db, user.email, title, body or title)
            n.emailed = bool(res.get("sent"))
    if commit:
        db.commit()
    return n


def notify_all_users(db, kind, title, body="", link="", email=False):
    """Broadcast to every applicant (role=user) — used for new bids."""
    users = db.query(models.User).filter_by(role=models.ROLE_USER, is_active=True).all()
    for u in users:
        notify(db, u.id, kind, title, body, link, email=email, commit=False)
    db.commit()
    return len(users)
