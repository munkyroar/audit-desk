> **Deploying this on the internet?** See `DEPLOYMENT.md` for the hardened
> multi-container setup (rate limiting, security headers, TLS, brute-force
> lockout, encrypted-at-rest mail credentials). This doc is the app-level
> security model; `DEPLOYMENT.md` is the infrastructure that should sit in
> front of it in production.

# Audit Desk — two-portal setup

One FastAPI backend serves three surfaces, separated by **role**, not by luck:

| Surface | Who | Exposure | How it's protected |
|---|---|---|---|
| **User portal** (`frontend-portal/`) | grantees (`user`) | Internet | public signup only; everything else needs login; a `user` gets 403 on all admin/auditor endpoints |
| **Audit workspace** (`frontend/`) | `auditor`, `super_admin` | Intranet (installed by your team) | all `/api/{summary,dashboard,...}` gated to auditor+super_admin |
| **Admin control plane** (tabs in the audit workspace) | `super_admin` only | Intranet | all `/api/admin/*` gated to super_admin |

The user portal calls the backend; the backend enforces that a portal user can
only reach `/api/portal/*` and `/api/auth/*`. Auditor and super-admin endpoints
return **403** to a user even if the request is hand-crafted (verified).

## First-time setup

```bash
cd backend
pip install -r requirements.txt
export AUTH_SECRET_KEY="$(python -c 'import secrets;print(secrets.token_hex(32))')"
python bootstrap.py <super_admin_username> <password> <email>   # creates super-admin + default forms/patterns
python seed.py                                                   # optional: demo audit data
python create_user.py jane <pw> auditor "Jane Auditor"          # add auditors directly if you want
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Build the two frontends:

```bash
cd frontend && npm install && npm run build            # audit workspace (served at / by the backend)
cd ../frontend-portal && npm install && npm run build   # user portal (serve separately, internet-facing)
```

## The signup → credentials flow

1. A prospective user opens the **portal**, fills in the signup form (fields are
   whatever the super-admin configured), submits their **email**. It lands as a
   pending `SignupRequest`.
2. The **super-admin** opens *Roles & Access*, picks a role, clicks **Approve**.
   The system generates a **username + strong password**, stores only the hash,
   and emails the plaintext once (email is a stub — see below).
3. The user logs in with those credentials and is **forced to change the
   password** on first sign-in.

## Required environment variables

| Var | Purpose |
|---|---|
| `AUTH_SECRET_KEY` | **required.** JWT signing key. App refuses to start without it (set `AUTH_ALLOW_RANDOM_KEY=1` only for throwaway local testing). |
| `DATABASE_URL` | PostgreSQL DSN. Defaults to SQLite. |
| `ALLOWED_ORIGINS` | comma-separated origins for the portal (needed for the cross-origin session cookie). If unset, CORS falls back to `*` **without** credentials. |
| `COOKIE_INSECURE=1` | allow the session cookie over plain HTTP (local dev only; omit in production so `Secure` is set). |
| `EMAIL_DEBUG=1` | print generated-credential emails to the server log until real email is wired. |
| `MAIL_ENCRYPTION_KEY` | Fernet key used to encrypt the SMTP password at rest (`python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`). Falls back to a key derived from `AUTH_SECRET_KEY` if unset -- fine for dev, set it explicitly in production. |
| `ALLOWED_HOSTS` | comma-separated hostnames this instance answers to (`TrustedHostMiddleware`). Defaults to `*`; set it in production. |
| `ENVIRONMENT=production` | disables `/docs`, `/redoc`, `/openapi.json`, and refuses to start with a wildcard CORS policy if `ALLOWED_ORIGINS` isn't set. |
| `REDIS_URL` | backs the login/signup rate limiter so limits hold across multiple workers/containers. Falls back to in-process memory (fine for a single dev process only) if unset. |

## Wiring real email later

`backend/app/provisioning.py` → `send_credentials_email()` is the only place to
change. Drop in SMTP/SendGrid there; every caller already goes through it.
Same for the portal's *Forgot password* screen, which currently posts intent and
shows a neutral confirmation.

## Security notes

- Passwords: bcrypt. Sessions: JWT in an `HttpOnly`, `SameSite=Lax`, `Secure`
  cookie, each with a `jti` tracked in `active_sessions` so the super-admin can
  see who's online and revoke a session (instant server-side sign-out).
- Deactivating a user immediately revokes their live sessions.
- Every privileged action (role change, approval, form/template edit, revoke)
  is written to an append-only `audit_log`.
- Uploads are size-capped (15 MB), extension-checked, and magic-byte checked
  (an `.xlsx` must actually be a zip container, a `.pdf` must actually start
  with `%PDF-`) before anything is parsed; the portal upload is a two-step
  **precheck → confirm** so nothing enters the queue unconfirmed.
- Self-lockout guards: a super-admin can't demote or deactivate their own account.
- Login brute-force lockout: 5 wrong passwords locks the account for 15
  minutes, independent of IP (so rotating IPs doesn't help an attacker).
- Rate limiting on `/api/auth/login` and `/api/portal/public/signup`, both at
  the nginx layer and in the app (`slowapi`, Redis-backed in production).
- Security response headers (CSP, HSTS, X-Frame-Options, X-Content-Type-Options,
  Referrer-Policy, Permissions-Policy) on every response.
- The SMTP mailbox password is encrypted at rest (Fernet, `MAIL_ENCRYPTION_KEY`).

## Re-seed gotcha (unchanged)

`python seed.py` (without `--keep-data`) wipes the users table too — re-run
`bootstrap.py` afterwards.

## Role-based routing between the two apps

Both apps share one login. After sign-in the app checks the role and sends the
person to the right place:

- **user** → stays on the portal (submit documents, download reports)
- **auditor / super_admin** → redirected from the portal to the audit workspace
- a **user** who opens the audit workspace by mistake gets a "go to the portal" link

The redirect URLs are configurable (defaults shown):

| Var | Used by | Default |
|---|---|---|
| `VITE_ADMIN_URL` | portal → where to send auditors/super-admins | `http://localhost:8000` |
| `VITE_PORTAL_URL` | audit workspace → where to send stray users | `http://localhost:5174` |

Set them at build time, e.g. in PowerShell before `npm run build`:
`$env:VITE_ADMIN_URL = "https://audit.internal.agency.gov"`
