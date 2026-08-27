"""AI Financial Audit Platform — FastAPI application.

Serves the JSON API under /api and, when present, the built React dashboard
from ../frontend/dist at the root path. Every route except /api/auth/* requires
a valid session cookie -- see app/auth.py for why cookies, not header tokens.
"""
import os

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from .auth import require_admin
from .database import Base, engine
from .security import SecurityHeadersMiddleware, limiter
from .routers import (admin_router, auth_router, core, portal_router,
                      portfolio, query, reports, uploads,
                      lifecycle, finance, objectives, monitoring, common,
                      closeout)

Base.metadata.create_all(engine)
# add any columns introduced after the initial release to existing dev DBs
from .migrate import run_light_migrations
run_light_migrations(engine)

# ENVIRONMENT=production (set by the container images / docker-compose) turns
# on the stricter defaults below: no interactive API docs, no silent CORS
# wildcard. Local/dev runs (ENVIRONMENT unset) keep the old convenient
# behavior so `uvicorn app.main:app` still just works.
IS_PRODUCTION = os.environ.get("ENVIRONMENT", "development").lower() == "production"

app = FastAPI(title="AI Financial Audit Platform", version="1.0.0",
              description="Prototype: automated ingestion, compliance checking, "
                          "anomaly detection, risk triage and auditor review for "
                          "a project funding agency.",
              docs_url=None if IS_PRODUCTION else "/docs",
              redoc_url=None if IS_PRODUCTION else "/redoc",
              openapi_url=None if IS_PRODUCTION else "/openapi.json")

# Rate limiting (per-IP; see app/security.py). Individual sensitive endpoints
# (login, signup) carry their own tighter @limiter.limit(...) decorators.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Only accept requests for hosts we actually expect. In production this is
# always fronted by nginx on the container network, so ALLOWED_HOSTS should
# list the public domain(s); "*" (default) keeps local/dev friction-free.
# "localhost"/"127.0.0.1" are always allowed on top of whatever's configured --
# Docker's own HEALTHCHECK (and `docker compose exec ... curl localhost:8000`
# style debugging) hits the container over loopback with Host: localhost,
# which has nothing to do with what public domain(s) the app is deployed
# under, so it shouldn't be excluded by that setting.
_hosts = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "*").split(",") if h.strip()]
if _hosts and "*" not in _hosts:
    for _local in ("localhost", "127.0.0.1"):
        if _local not in _hosts:
            _hosts.append(_local)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=_hosts or ["*"])

app.add_middleware(SecurityHeadersMiddleware)

# CORS: the user portal and admin app may live on different origins. Set
# ALLOWED_ORIGINS (comma-separated) in production; credentials must be allowed
# so the session cookie is sent cross-origin. "*" + credentials is invalid, so
# we only fall back to "*" when no origins are configured -- and in production
# that fallback is refused outright rather than silently wide-opened, since an
# internet-facing deployment without ALLOWED_ORIGINS set is a misconfiguration,
# not a valid state.
_origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
if not _origins and IS_PRODUCTION:
    raise RuntimeError(
        "ALLOWED_ORIGINS must be set in production (ENVIRONMENT=production) -- "
        "refusing to start with a wildcard CORS policy on the public internet.")
if _origins:
    app.add_middleware(CORSMiddleware, allow_origins=_origins,
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
else:
    app.add_middleware(CORSMiddleware, allow_origins=["*"],
                       allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    """Unauthenticated liveness/readiness probe for Docker/load-balancer
    healthchecks -- deliberately separate from /api/summary, which requires
    an auditor session and can't be used as a public healthcheck target."""
    return {"status": "ok"}

# --- Public / auth (no role gate) ---
app.include_router(auth_router.router)          # login/logout/me/change-password
app.include_router(portal_router.public)        # public signup + signup form

# --- User portal (any logged-in role; guarded inside the router) ---
app.include_router(portal_router.router)

# --- Super-admin control plane (gated to super_admin inside the router) ---
app.include_router(admin_router.router)

# --- The audit project itself: auditor + super_admin only ---
_admin = Depends(require_admin)
app.include_router(core.router, dependencies=[_admin])
app.include_router(portfolio.router, dependencies=[_admin])
app.include_router(reports.router, dependencies=[_admin])
app.include_router(query.router, dependencies=[_admin])
app.include_router(uploads.router, dependencies=[_admin])

# --- Expanded scope: lifecycle, divisions, shared services ---
# Each router carries its own role gate internally (see the router definitions),
# so they're mounted plainly here.
app.include_router(lifecycle.user_router)     # user: submit/track proposals (any role)
app.include_router(lifecycle.bid_router)      # bids: board posts, all list
app.include_router(lifecycle.eval_router)     # evaluation: review/meet/decide
app.include_router(finance.router)            # finance: disburse + usage bar
app.include_router(finance.approve_router)    # monitoring/eval: usage-bar re-approval
app.include_router(finance.plan_router)       # phases/categories + spending ingestion
app.include_router(objectives.router)         # objectives + KPIs (owner or eval)
app.include_router(monitoring.router)         # monitoring: review uploads, flag
app.include_router(monitoring.eval_flags)     # evaluation: handle escalated flags
app.include_router(common.timeline_router)    # project timeline (any role, own-project scoped)
app.include_router(common.projects_router)    # shared staff projects list (all divisions)
app.include_router(common.notif_router)       # per-user notifications
app.include_router(common.board_router)       # board oversight (read-only + flag)
app.include_router(common.contact_router)     # contact info storage
app.include_router(closeout.router)           # final report, completion letter, close

DIST = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "frontend", "dist")
if os.path.isdir(DIST):
    app.mount("/", StaticFiles(directory=DIST, html=True), name="spa")
else:  # API-only mode (frontend not built yet)
    @app.get("/")
    def root():
        return {"service": "AI Financial Audit Platform API",
                "docs": "/docs", "hint": "build the frontend to serve the dashboard here"}
