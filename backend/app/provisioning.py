"""Credential generation + email delivery (stubbed).

When a super-admin approves a signup, we mint a username and a strong random
password, store only the bcrypt hash, and email the plaintext once. The email
sender is a stub for now -- swap _send_email's body for real SMTP/SendGrid
later without touching callers.
"""
import os
import re
import secrets
import string

from sqlalchemy.orm import Session

from . import models
from .auth import hash_password

_ALPHABET = string.ascii_letters + string.digits
_WORD = re.compile(r"[^a-z0-9]+")


def _slug(email: str) -> str:
    local = (email or "user").split("@")[0].lower()
    return _WORD.sub(".", local).strip(".") or "user"


def unique_username(db: Session, email: str) -> str:
    base = _slug(email)
    candidate = base
    n = 1
    while db.query(models.User).filter_by(username=candidate).first():
        n += 1
        candidate = f"{base}{n}"
    return candidate


def generate_password(length: int = 14) -> str:
    # ensure at least one of each class for a strong generated secret
    while True:
        pw = "".join(secrets.choice(_ALPHABET) for _ in range(length))
        if (any(c.islower() for c in pw) and any(c.isupper() for c in pw)
                and any(c.isdigit() for c in pw)):
            return pw


def send_credentials_email(email: str, username: str, password: str, role: str):
    """Stub. Real delivery plugs in here later (SMTP/SendGrid)."""
    body = (f"Your Audit Desk account has been approved.\n\n"
            f"  Username: {username}\n"
            f"  Temporary password: {password}\n"
            f"  Role: {role}\n\n"
            f"You'll be asked to change your password on first sign-in.")
    if os.environ.get("EMAIL_DEBUG") == "1":
        print(f"\n--- [EMAIL to {email}] ---\n{body}\n--- end ---\n")
    # TODO: real transport. For now we return the body so the caller/UI can
    # surface it (and, in dev, the super-admin can hand it over manually).
    return {"to": email, "delivered": False, "preview": body}


def provision_user(db: Session, signup: models.SignupRequest, role: str,
                   display_name: str = None):
    """Turn an approved signup into a real User with generated credentials."""
    username = unique_username(db, signup.email)
    password = generate_password()
    user = models.User(
        username=username,
        email=signup.email,
        hashed_password=hash_password(password),
        display_name=display_name or signup.form_data.get("full_name") or username,
        role=role,
        is_active=True,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    delivery = send_credentials_email(signup.email, username, password, role)
    return user, password, delivery
