"""Super-admin control plane: dynamic forms, report templates, role assignment,
signup approvals, and the live-sessions view. Everything here is gated to
super_admin. Auditors/admins do NOT get in.
"""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models
from ..auth import require_super_admin, log_action
from ..crypto import encrypt
from ..database import get_db
from ..provisioning import provision_user

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_super_admin)])


# ---- Dynamic forms -------------------------------------------------------

class FormBody(BaseModel):
    title: str
    fields: list        # [{name,label,type,required,options?,help?}]


@router.get("/forms")
def list_forms(db: Session = Depends(get_db)):
    return [{"key": f.key, "title": f.title, "fields": f.fields,
             "updated_by": f.updated_by, "updated_at": f.updated_at}
            for f in db.query(models.FormConfig).all()]


@router.get("/forms/{key}")
def get_form(key: str, db: Session = Depends(get_db)):
    f = db.query(models.FormConfig).filter_by(key=key).first()
    if not f:
        raise HTTPException(404, "form not found")
    return {"key": f.key, "title": f.title, "fields": f.fields}


@router.put("/forms/{key}")
def upsert_form(key: str, body: FormBody, db: Session = Depends(get_db),
                actor: models.User = Depends(require_super_admin)):
    f = db.query(models.FormConfig).filter_by(key=key).first()
    if not f:
        f = models.FormConfig(key=key)
        db.add(f)
    f.title = body.title
    f.fields = body.fields
    f.updated_by = actor.username
    f.updated_at = dt.datetime.utcnow()
    db.commit()
    log_action(db, actor.username, "form.update", key, field_count=len(body.fields))
    return {"key": f.key, "title": f.title, "fields": f.fields}


# ---- Report templates (patterns) ----------------------------------------

class TemplateBody(BaseModel):
    name: str
    description: str = ""
    layout: dict = {}
    is_active: bool = True


@router.get("/templates")
def list_templates(db: Session = Depends(get_db)):
    return [_template_out(t) for t in db.query(models.ReportTemplate).all()]


@router.put("/templates/{key}")
def upsert_template(key: str, body: TemplateBody, db: Session = Depends(get_db),
                    actor: models.User = Depends(require_super_admin)):
    t = db.query(models.ReportTemplate).filter_by(key=key).first()
    if not t:
        t = models.ReportTemplate(key=key)
        db.add(t)
    t.name = body.name
    t.description = body.description
    t.layout = body.layout
    t.is_active = body.is_active
    t.updated_by = actor.username
    t.updated_at = dt.datetime.utcnow()
    db.commit()
    log_action(db, actor.username, "template.update", key)
    return _template_out(t)


@router.delete("/templates/{key}")
def delete_template(key: str, db: Session = Depends(get_db),
                    actor: models.User = Depends(require_super_admin)):
    t = db.query(models.ReportTemplate).filter_by(key=key).first()
    if not t:
        raise HTTPException(404, "template not found")
    db.delete(t)
    db.commit()
    log_action(db, actor.username, "template.delete", key)
    return {"ok": True}


def _template_out(t):
    return {"key": t.key, "name": t.name, "description": t.description,
            "layout": t.layout, "is_active": t.is_active,
            "updated_by": t.updated_by, "updated_at": t.updated_at}


# ---- Signup approvals ----------------------------------------------------

class ApproveBody(BaseModel):
    role: str
    display_name: str | None = None


@router.get("/signups")
def list_signups(status: str = "pending", db: Session = Depends(get_db)):
    q = db.query(models.SignupRequest)
    if status != "all":
        q = q.filter_by(status=status)
    rows = q.order_by(models.SignupRequest.created_at.desc()).all()
    return [{"id": s.id, "email": s.email, "form_data": s.form_data,
             "status": s.status, "assigned_role": s.assigned_role,
             "created_at": s.created_at} for s in rows]


@router.post("/signups/{sid}/approve")
def approve_signup(sid: int, body: ApproveBody, db: Session = Depends(get_db),
                   actor: models.User = Depends(require_super_admin)):
    if body.role not in models.ALL_ROLES:
        raise HTTPException(422, f"role must be one of {models.ALL_ROLES}")
    s = db.get(models.SignupRequest, sid)
    if not s:
        raise HTTPException(404, "signup not found")
    if s.status != "pending":
        raise HTTPException(409, f"signup already {s.status}")
    if db.query(models.User).filter_by(email=s.email).first():
        raise HTTPException(409, "a user with this email already exists")

    user, password, delivery = provision_user(db, s, body.role, body.display_name)
    s.status = "approved"
    s.assigned_role = body.role
    s.resulting_user_id = user.id
    s.reviewed_by = actor.username
    s.reviewed_at = dt.datetime.utcnow()
    db.commit()
    log_action(db, actor.username, "signup.approve", s.email, role=body.role,
               username=user.username)
    # delivery.preview lets dev surface the generated password when EMAIL_DEBUG
    # isn't wired to a real inbox yet.
    return {"username": user.username, "role": body.role, "email": s.email,
            "email_delivery": delivery}


@router.post("/signups/{sid}/reject")
def reject_signup(sid: int, db: Session = Depends(get_db),
                  actor: models.User = Depends(require_super_admin)):
    s = db.get(models.SignupRequest, sid)
    if not s:
        raise HTTPException(404, "signup not found")
    s.status = "rejected"
    s.reviewed_by = actor.username
    s.reviewed_at = dt.datetime.utcnow()
    db.commit()
    log_action(db, actor.username, "signup.reject", s.email)
    return {"ok": True}


# ---- Users & roles -------------------------------------------------------

class RoleBody(BaseModel):
    role: str


@router.get("/users")
def list_users(db: Session = Depends(get_db)):
    return [{"id": u.id, "username": u.username, "email": u.email,
             "display_name": u.display_name, "role": u.role,
             "is_active": u.is_active, "last_login_at": u.last_login_at}
            for u in db.query(models.User).order_by(models.User.username).all()]


@router.put("/users/{uid}/role")
def set_role(uid: int, body: RoleBody, db: Session = Depends(get_db),
             actor: models.User = Depends(require_super_admin)):
    if body.role not in models.ALL_ROLES:
        raise HTTPException(422, f"role must be one of {models.ALL_ROLES}")
    u = db.get(models.User, uid)
    if not u:
        raise HTTPException(404, "user not found")
    if u.id == actor.id and body.role != models.ROLE_SUPER_ADMIN:
        raise HTTPException(400, "you can't demote your own super-admin account")
    old = u.role
    u.role = body.role
    db.commit()
    log_action(db, actor.username, "user.role_change", u.username,
               old_role=old, new_role=body.role)
    return {"id": u.id, "username": u.username, "role": u.role}


@router.put("/users/{uid}/active")
def set_active(uid: int, active: bool, db: Session = Depends(get_db),
               actor: models.User = Depends(require_super_admin)):
    u = db.get(models.User, uid)
    if not u:
        raise HTTPException(404, "user not found")
    if u.id == actor.id and not active:
        raise HTTPException(400, "you can't deactivate your own account")
    u.is_active = active
    if not active:  # kill their live sessions immediately
        db.query(models.ActiveSession).filter_by(user_id=u.id, revoked=False)\
          .update({"revoked": True})
    db.commit()
    log_action(db, actor.username, "user.active_change", u.username, active=active)
    return {"id": u.id, "is_active": u.is_active}


# ---- Live sessions -------------------------------------------------------

@router.get("/sessions")
def live_sessions(db: Session = Depends(get_db)):
    cutoff = dt.datetime.utcnow() - dt.timedelta(hours=12)
    rows = (db.query(models.ActiveSession)
            .filter_by(revoked=False)
            .filter(models.ActiveSession.last_seen_at >= cutoff)
            .order_by(models.ActiveSession.last_seen_at.desc()).all())
    return [{"id": r.id, "username": r.username, "role": r.role, "ip": r.ip,
             "user_agent": r.user_agent, "created_at": r.created_at,
             "last_seen_at": r.last_seen_at} for r in rows]


@router.post("/sessions/{sess_id}/revoke")
def revoke_session(sess_id: int, db: Session = Depends(get_db),
                   actor: models.User = Depends(require_super_admin)):
    r = db.get(models.ActiveSession, sess_id)
    if not r:
        raise HTTPException(404, "session not found")
    r.revoked = True
    db.commit()
    log_action(db, actor.username, "session.revoke", r.username)
    return {"ok": True}


# ── Mail configuration (super-admin sets the sending mailbox) ──────────────

class MailBody(BaseModel):
    smtp_host: str
    smtp_port: int = 587
    use_tls: bool = True
    username: str
    password: str
    from_name: str = "Audit Desk"
    from_email: str = ""


@router.get("/mail")
def get_mail(db: Session = Depends(get_db)):
    c = db.query(models.MailConfig).filter_by(is_active=True).first()
    if not c:
        return {"configured": False}
    # never return the password
    return {"configured": True, "smtp_host": c.smtp_host, "smtp_port": c.smtp_port,
            "use_tls": c.use_tls, "username": c.username, "from_name": c.from_name,
            "from_email": c.from_email}


@router.put("/mail")
def set_mail(body: MailBody, db: Session = Depends(get_db),
             actor: models.User = Depends(require_super_admin)):
    c = db.query(models.MailConfig).filter_by(is_active=True).first()
    if not c:
        c = models.MailConfig(is_active=True); db.add(c)
    c.smtp_host = body.smtp_host; c.smtp_port = body.smtp_port; c.use_tls = body.use_tls
    c.username = body.username; c.password = encrypt(body.password)
    c.from_name = body.from_name; c.from_email = body.from_email or body.username
    c.updated_by = actor.username
    c.updated_at = dt.datetime.utcnow()
    db.commit()
    log_action(db, actor.username, "mail.config", body.smtp_host)
    return {"ok": True}


@router.post("/mail/test")
def test_mail(db: Session = Depends(get_db), actor: models.User = Depends(require_super_admin)):
    from ..mailer import send_mail
    res = send_mail(db, actor.email or "test@example.com", "Audit Desk test email",
                    "This is a test message from Audit Desk mail configuration.")
    return res
