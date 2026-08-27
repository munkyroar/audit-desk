"""Outgoing email via a team member's own mailbox (SMTP).

The active MailConfig row holds the sender's SMTP host/port/user/password (e.g.
a Gmail address + app password). send_mail() uses it. If no config exists or
EMAIL_DEBUG=1, the message is printed to the server log instead of sent, so the
system is fully testable without real mail set up.

The SMTP password is encrypted at rest (Fernet, see app/crypto.py) -- it's
written encrypted by admin_router's PUT /api/admin/mail and decrypted only
here, right before use.
"""
import os
import smtplib
from email.mime.text import MIMEText
from email.utils import formataddr

from . import models
from .crypto import decrypt


def _active_config(db):
    return (db.query(models.MailConfig)
            .filter_by(is_active=True)
            .order_by(models.MailConfig.updated_at.desc()).first())


def send_mail(db, to_email, subject, body):
    """Best-effort send. Returns a dict describing what happened. Never raises
    into the caller — a mail failure must not break the workflow action."""
    cfg = _active_config(db)
    debug = os.environ.get("EMAIL_DEBUG") == "1"

    if cfg is None or debug:
        reason = "no active mail config" if cfg is None else "EMAIL_DEBUG"
        print(f"\n--- [EMAIL:{reason}] to={to_email} ---\nSubject: {subject}\n\n{body}\n--- end ---\n")
        return {"to": to_email, "sent": False, "debug": True, "reason": reason}

    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = formataddr((cfg.from_name or "Audit Desk", cfg.from_email or cfg.username))
        msg["To"] = to_email
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=15) as s:
            if cfg.use_tls:
                s.starttls()
            s.login(cfg.username, decrypt(cfg.password))
            s.send_message(msg)
        return {"to": to_email, "sent": True}
    except Exception as e:
        print(f"[EMAIL ERROR] {to_email}: {e}")
        return {"to": to_email, "sent": False, "error": str(e)}
