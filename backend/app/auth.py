"""Cookie-based session auth with roles and server-side session tracking.

Cookie-based (not a bearer token in localStorage) on purpose: invoice PDF and
findings-letter links are plain <a href> tags, and a link click can't attach a
custom header. A cookie rides along on both fetch() calls and link clicks, so
downloads work without special-casing.

Every issued token carries a `jti` recorded in the active_sessions table. That
gives us two things the original lacked: the super-admin can see who is logged
in right now, and we can revoke a session server-side (logout, or force-kick).
"""
import datetime as dt
import os
import secrets

import bcrypt
from fastapi import Cookie, Depends, HTTPException, Request
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from . import models
from .database import get_db

# Fail loud rather than silently minting a throwaway key that resets every
# restart. In production AUTH_SECRET_KEY must be set. Only local dev (explicit
# AUTH_ALLOW_RANDOM_KEY=1) is allowed to fall back to a random key.
SECRET_KEY = os.environ.get("AUTH_SECRET_KEY")
if not SECRET_KEY:
    if os.environ.get("AUTH_ALLOW_RANDOM_KEY") == "1":
        SECRET_KEY = secrets.token_hex(32)
        print("WARNING: AUTH_SECRET_KEY not set -- using a random key for this run "
              "(AUTH_ALLOW_RANDOM_KEY=1). Every restart invalidates sessions.")
    else:
        raise RuntimeError(
            "AUTH_SECRET_KEY is not set. Set it to a long random value, or set "
            "AUTH_ALLOW_RANDOM_KEY=1 for throwaway local testing.")

ALGORITHM = "HS256"
TOKEN_HOURS = 12
COOKIE_NAME = "audit_session"
# Secure cookie by default; allow HTTP only when explicitly in insecure local dev.
COOKIE_SECURE = os.environ.get("COOKIE_INSECURE") != "1"


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_token(username: str, jti: str) -> str:
    expires = dt.datetime.utcnow() + dt.timedelta(hours=TOKEN_HOURS)
    return jwt.encode({"sub": username, "jti": jti, "exp": expires},
                      SECRET_KEY, algorithm=ALGORITHM)


def set_session_cookie(response, token: str):
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, samesite="lax",
        secure=COOKIE_SECURE, max_age=TOKEN_HOURS * 3600, path="/")


def get_current_user(
    request: Request,
    audit_session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> models.User:
    if not audit_session:
        raise HTTPException(401, "Not authenticated")
    try:
        payload = jwt.decode(audit_session, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(401, "Session expired or invalid -- please log in again")

    jti = payload.get("jti")
    sess = db.query(models.ActiveSession).filter_by(jti=jti).first() if jti else None
    if not sess or sess.revoked:
        raise HTTPException(401, "Session has been revoked -- please log in again")

    user = db.query(models.User).filter_by(username=payload.get("sub")).first()
    if not user:
        raise HTTPException(401, "User no longer exists")
    if not user.is_active:
        raise HTTPException(403, "This account has been deactivated")

    # lightweight liveness tracking for the "who's online" view
    sess.last_seen_at = dt.datetime.utcnow()
    db.commit()
    return user


def require_roles(*allowed):
    """Dependency factory: gate a router/endpoint to specific roles.

        admin_only = require_roles(ROLE_AUDITOR, ROLE_SUPER_ADMIN)
        @router.get(..., dependencies=[Depends(admin_only)])
    """
    allowed = set(allowed)

    def _guard(user: models.User = Depends(get_current_user)) -> models.User:
        if user.role not in allowed:
            raise HTTPException(403, "You don't have access to this area")
        return user

    return _guard


# Convenience guards used across routers.
require_super_admin = require_roles(models.ROLE_SUPER_ADMIN)
# "admin" = evaluation-level access to the audit workspace (auditor kept as alias).
require_admin = require_roles(models.ROLE_EVALUATION, models.ROLE_AUDITOR,
                             models.ROLE_SUPER_ADMIN)
require_any = require_roles(*models.ALL_ROLES)

# Division guards. super_admin passes all of them; board can read across the org.
require_evaluation = require_roles(models.ROLE_EVALUATION, models.ROLE_AUDITOR,
                                  models.ROLE_SUPER_ADMIN)
require_monitoring = require_roles(models.ROLE_MONITORING, models.ROLE_SUPER_ADMIN)
require_finance = require_roles(models.ROLE_FINANCE, models.ROLE_SUPER_ADMIN)
require_board = require_roles(models.ROLE_BOARD, models.ROLE_SUPER_ADMIN)
# any staff member (not applicants) — for shared reads like a project timeline.
require_staff = require_roles(*models.STAFF_ROLES)

# Read guards: the board oversees the whole org, so it can *view* each division's
# data. Write endpoints still depend on the strict require_* guards above (which
# exclude board), so board access stays read-only.
require_evaluation_read = require_roles(models.ROLE_EVALUATION, models.ROLE_AUDITOR,
                                       models.ROLE_SUPER_ADMIN, models.ROLE_BOARD)
require_monitoring_read = require_roles(models.ROLE_MONITORING, models.ROLE_SUPER_ADMIN,
                                       models.ROLE_BOARD)
require_finance_read = require_roles(models.ROLE_FINANCE, models.ROLE_SUPER_ADMIN,
                                    models.ROLE_BOARD)


def log_action(db: Session, actor: str, action: str, target: str = None, **detail):
    db.add(models.AuditLog(actor=actor, action=action, target=target, detail=detail))
    db.commit()
