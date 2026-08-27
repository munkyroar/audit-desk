# Deploying Audit Desk on the internet

Two deploy paths exist now:

| | Legacy single-container | **Multi-container (recommended)** |
|---|---|---|
| File | `Dockerfile` | `docker-compose.yml` (+ `docker-compose.prod.yml` for TLS) |
| Database | SQLite, in the container | Postgres, its own container + volume |
| Process model | one `uvicorn` process | `gunicorn` + several `uvicorn` workers |
| Static files | served by Python | served by nginx (faster, gzip, caching) |
| Rate limiting | none | nginx + app-level, backed by Redis |
| Good for | quick demo, Render free tier | real traffic, real users |

This doc covers the multi-container path. If you just want the old single
click-to-deploy demo, `README.md`'s "Option A" still works unchanged.

## 1. What changed and why (read this first)

The app already had solid bones -- bcrypt, JWT-in-httpOnly-cookie sessions,
per-role guards, an audit log. What was missing for putting it on the open
internet:

- **No brute-force protection on login.** Fixed: 5 wrong passwords locks the
  account for 15 minutes (`backend/app/security.py`), independent of the
  per-IP rate limit nginx and the app both also apply (so an attacker
  rotating IPs still hits the account-level wall).
- **No rate limiting anywhere.** Fixed: nginx (`limit_req`) in front, plus
  `slowapi` on `/api/auth/login` and `/api/portal/public/signup` in the app
  itself, backed by Redis so the limits hold across every worker/container
  instead of resetting per-process.
- **No security response headers.** Fixed: CSP, HSTS, X-Frame-Options,
  X-Content-Type-Options, Referrer-Policy, Permissions-Policy on every
  response (`SecurityHeadersMiddleware`).
- **SMTP password stored in plaintext in the database** (this was flagged as
  a TODO in the original code). Fixed: encrypted at rest with Fernet
  (`backend/app/crypto.py`), keyed by `MAIL_ENCRYPTION_KEY`.
- **File uploads only checked the filename extension.** Fixed: a magic-byte
  check confirms an uploaded "report.xlsx" is actually a zip container and a
  "invoice.pdf" actually starts with `%PDF-` before either is parsed.
- **CORS silently fell back to `*` (allow any origin)** if `ALLOWED_ORIGINS`
  wasn't set. Fixed: refuses to start in production without it set
  explicitly, rather than quietly running wide open.
- **API docs (`/docs`, `/openapi.json`) exposed publicly** -- fine for a demo,
  unnecessary information disclosure on a production admin API. Fixed:
  disabled automatically when `ENVIRONMENT=production`.
- **`/api/summary` was the documented healthcheck target but requires an
  admin login** -- Render (or Docker) would have marked the app permanently
  unhealthy. Fixed: added a real public `/api/health`; `render.yaml` and both
  Dockerfiles point at it now.
- **SQLite under real concurrent write load is a bottleneck** (single writer
  lock) -- switched the recommended deploy to Postgres.
- **Single container running everything as root**, no isolation between the
  API, the database, and the two frontends. Fixed by this whole
  docker-compose split: each piece is its own container, non-root where it
  runs app code, Postgres/Redis unreachable from the internet or from nginx
  (only the backend can reach them -- see the `data_net` / `web_net` split in
  `docker-compose.yml`).

## 2. Prerequisites

- A server (VM, droplet, etc.) with Docker + the Compose plugin installed.
- Two DNS records pointing at that server: one for the staff workspace
  (e.g. `admin.yourdomain.com`), one for the grantee portal (e.g.
  `portal.yourdomain.com`). They can be subdomains of the same domain.
- If you want nginx to handle HTTPS itself (recommended unless you're already
  behind a load balancer/CDN that does TLS): nothing else needed up front,
  certs come in step 5.

## 3. Configure

```bash
cp .env.example .env
```

Fill in `.env`:

- `ADMIN_DOMAIN`, `PORTAL_DOMAIN` -- your two real domains.
- `AUTH_SECRET_KEY` -- `python3 -c "import secrets;print(secrets.token_hex(32))"`
- `MAIL_ENCRYPTION_KEY` -- `python3 -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`
- `POSTGRES_PASSWORD`, `REDIS_PASSWORD` -- `python3 -c "import secrets;print(secrets.token_urlsafe(24))"` (run twice)
- `ALLOWED_ORIGINS` -- `https://admin.yourdomain.com,https://portal.yourdomain.com`
- `ALLOWED_HOSTS` -- `admin.yourdomain.com,portal.yourdomain.com`

Keep `.env` out of git (it already is, via `.gitignore`) and off any shared
drive -- these are the keys to the whole app.

## 4. First boot (HTTP, no TLS yet)

```bash
docker compose up -d --build
docker compose ps                 # wait for backend/postgres/redis to be healthy
docker compose exec backend python bootstrap.py <admin_user> "<StrongPassw0rd!>" <you@agency.org> --demo
```

`--demo` seeds one user per division (see `RUN_GUIDE.md`); drop it once you
have real staff accounts. At this point the site is reachable over plain
HTTP on port 80 at both domains -- fine to smoke-test, not fine to leave that
way with real user data flowing through it.

Regenerating the synthetic showcase dataset (`python seed.py`) is optional
and mainly useful for demos -- skip it for a real deployment; it wipes the
`users` table too, so you'd have to re-run `bootstrap.py` after.

## 5. Turn on TLS (nginx terminates HTTPS)

Get certificates for both domains. The simplest route is certbot in
"standalone" mode (needs port 80 free momentarily -- stop the stack first):

```bash
docker compose down
mkdir -p certs/admin certs/portal
docker run --rm -p 80:80 -v "$(pwd)/certs/admin:/etc/letsencrypt/live/admin" \
  certbot/certbot certonly --standalone -d admin.yourdomain.com \
  --agree-tos -m you@agency.org -n
docker run --rm -p 80:80 -v "$(pwd)/certs/portal:/etc/letsencrypt/live/portal" \
  certbot/certbot certonly --standalone -d portal.yourdomain.com \
  --agree-tos -m you@agency.org -n
```

certbot writes `fullchain.pem`/`privkey.pem` under a dated subfolder; move or
symlink them so you end up with exactly:

```
certs/admin/fullchain.pem   certs/admin/privkey.pem
certs/portal/fullchain.pem  certs/portal/privkey.pem
```

Then bring the stack up with the TLS overlay:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Port 443 is now live with real certs, port 80 only redirects to it. Renew
certs every ~60 days (`certbot renew`, same volume paths) and restart nginx
(`docker compose restart nginx`) to pick up the renewed files.

If you're deploying behind a platform that already terminates TLS for you
(Cloudflare, an AWS/GCP load balancer, Render, etc.), skip this step
entirely -- `docker compose up -d --build` alone (step 4) is the whole
deployment; point that platform's TLS termination at port 80 on this host.

## 6. Restrict the staff workspace to your network (optional but recommended)

`RUN_GUIDE.md` describes the workspace as intranet-facing and the portal as
the only truly public surface. To enforce that at the network edge (not just
by role, which the app already does), edit the commented allowlist in
whichever nginx template you're using
(`nginx/templates/default.conf.template` or `tls.conf.template`, in the
`${ADMIN_DOMAIN}` server block):

```nginx
allow 203.0.113.0/24;   # your office / VPN CIDR
deny  all;
```

Rebuild/restart nginx after editing. Anyone outside that range hitting
`admin.yourdomain.com` gets refused at nginx, before the request ever reaches
the app.

## 7. Operating notes

- **Backups**: `docker compose exec postgres pg_dump -U audit audit_desk > backup.sql`.
  Uploaded documents live in the `uploads_data` named volume -- back that up
  too (`docker run --rm -v audit-platform-updated_uploads_data:/data -v $(pwd):/backup alpine tar czf /backup/uploads.tgz /data`,
  volume name may differ -- check `docker volume ls`).
- **Logs**: `docker compose logs -f backend` / `nginx`.
- **Scaling the API**: raise `WEB_CONCURRENCY` in `.env` (gunicorn workers per
  backend container) or run more backend replicas
  (`docker compose up -d --scale backend=3` -- nginx's `backend_upstream`
  round-robins across them automatically via Docker's internal DNS).
- **Rotating secrets**: changing `AUTH_SECRET_KEY` logs everyone out (all
  existing session tokens stop verifying). Changing `MAIL_ENCRYPTION_KEY`
  makes the currently-stored SMTP password unreadable -- re-enter it in
  Mail Config afterwards.
- **Health**: `/api/health` (backend, unauthenticated) and `/healthz`
  (nginx, per-domain) are what `docker compose ps` and any external uptime
  monitor should point at.
