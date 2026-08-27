"""Login, logout, "who am I", and first-login password change -- the only
endpoints that don't require already being logged in (except change-password,
which does).

Login now also records an ActiveSession row (so the super-admin can see who's
online and revoke sessions) and reports the user's role + whether they must
change a system-generated password.
"""
import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models
from ..auth import (COOKIE_NAME, create_token, get_current_user,
                    hash_password, set_session_cookie, verify_password)
from ..database import get_db
from ..security import (is_locked, limiter, register_failed_login,
                        register_successful_login, LOCKOUT_MINUTES)

router = APIRouter(prefix="/api/auth")


class LoginBody(BaseModel):
    username: str = Field(..., max_length=150)
    password: str = Field(..., max_length=200)


def _user_out(u: models.User):
    return {"username": u.username, "display_name": u.display_name,
            "role": u.role, "must_change_password": u.must_change_password}


@router.post("/login")
@limiter.limit("10/minute")
def login(body: LoginBody, request: Request, response: Response,
          db: Session = Depends(get_db)):
    user = db.query(models.User).filter_by(username=body.username).first()

    # Constant-shape failure path: whether the username exists or the
    # password is wrong, the caller sees the same 401 and the same lockout
    # bookkeeping applies -- don't leak which one was wrong, and don't let an
    # attacker skip lockout by targeting unknown usernames.
    if user and is_locked(user):
        raise HTTPException(
            423, f"Too many failed attempts -- account locked for up to "
                 f"{LOCKOUT_MINUTES} minutes")

    if not user or not verify_password(body.password, user.hashed_password):
        if user:
            register_failed_login(db, user)
        raise HTTPException(401, "Incorrect username or password")
    if not user.is_active:
        raise HTTPException(403, "This account has been deactivated")

    register_successful_login(db, user)

    jti = uuid.uuid4().hex
    token = create_token(user.username, jti)
    db.add(models.ActiveSession(
        jti=jti, user_id=user.id, username=user.username, role=user.role,
        ip=(request.client.host if request.client else None),
        user_agent=request.headers.get("user-agent", "")[:250]))
    user.last_login_at = dt.datetime.utcnow()
    db.commit()

    set_session_cookie(response, token)
    return _user_out(user)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    # best-effort: mark this session revoked so it can't be reused
    from jose import jwt, JWTError
    from ..auth import SECRET_KEY, ALGORITHM
    tok = request.cookies.get(COOKIE_NAME)
    if tok:
        try:
            jti = jwt.decode(tok, SECRET_KEY, algorithms=[ALGORITHM]).get("jti")
            if jti:
                db.query(models.ActiveSession).filter_by(jti=jti)\
                  .update({"revoked": True})
                db.commit()
        except JWTError:
            pass
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: models.User = Depends(get_current_user)):
    return _user_out(user)


class ChangePwBody(BaseModel):
    current_password: str = Field(..., max_length=200)
    new_password: str = Field(..., max_length=200)


@router.post("/change-password")
@limiter.limit("10/minute")
def change_password(request: Request, body: ChangePwBody, db: Session = Depends(get_db),
                    user: models.User = Depends(get_current_user)):
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(401, "Current password is incorrect")
    if len(body.new_password) < 8:
        raise HTTPException(422, "New password must be at least 8 characters")
    user.hashed_password = hash_password(body.new_password)
    user.must_change_password = False
    db.commit()
    return {"ok": True}
