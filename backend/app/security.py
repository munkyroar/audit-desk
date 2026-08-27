"""Internet-facing hardening: security headers, rate limiting, brute-force
lockout, and at-rest encryption helpers.

Kept in one module so main.py stays readable -- wire-up is a handful of calls,
the substance lives here.
"""
import datetime as dt
import os

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

# ---------------------------------------------------------------------------
# Security response headers
# ---------------------------------------------------------------------------
# Applied to every response. HSTS is only meaningful (and only sent) once the
# app is actually reached over HTTPS -- in production that's always true
# because nginx terminates TLS and is the only public entry point; in local
# dev (COOKIE_INSECURE=1) we skip it so http://localhost isn't nagged at.
_SEND_HSTS = os.environ.get("COOKIE_INSECURE") != "1"

# A conservative default CSP: the SPA is same-origin, loads no third-party
# scripts, and doesn't need inline scripts. `unsafe-inline` stays on style-src
# because Vite-built CSS and a couple of inline chart styles rely on it; every
# other directive is locked to 'self'. Tighten further (nonces) if a future
# frontend change introduces inline <script> tags.
_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "object-src 'none'"
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        )
        response.headers["Content-Security-Policy"] = _CSP
        if _SEND_HSTS:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains")
        # Static assets (uploaded PDFs, generated reports) should never be
        # framed or sniffed into something executable either.
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        return response


# ---------------------------------------------------------------------------
# Rate limiting (slowapi / limits). Falls back to an in-process memory store
# when REDIS_URL isn't set -- fine for a single dev process, but every prod
# deployment (multi-worker, multi-container) MUST set REDIS_URL so limits are
# shared across processes instead of trivially bypassed by hitting a
# different worker.
# ---------------------------------------------------------------------------
from slowapi import Limiter
from slowapi.util import get_remote_address

_REDIS_URL = os.environ.get("REDIS_URL")
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=_REDIS_URL or "memory://",
    default_limits=[],  # per-route limits are set explicitly where it matters
)


# ---------------------------------------------------------------------------
# Login brute-force lockout (per account, independent of the IP-based rate
# limiter above -- a distributed credential-stuffing attack rotates IPs, so
# the account-level counter is the layer that actually stops it).
# ---------------------------------------------------------------------------
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15


def is_locked(user) -> bool:
    return bool(user.locked_until and user.locked_until > dt.datetime.utcnow())


def register_failed_login(db, user) -> None:
    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    if user.failed_login_attempts >= MAX_FAILED_LOGINS:
        user.locked_until = dt.datetime.utcnow() + dt.timedelta(minutes=LOCKOUT_MINUTES)
    db.commit()


def register_successful_login(db, user) -> None:
    if user.failed_login_attempts or user.locked_until:
        user.failed_login_attempts = 0
        user.locked_until = None
        db.commit()
