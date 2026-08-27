> **Deploying this on the internet?** See `DEPLOYMENT.md` for the hardened
> multi-container setup (nginx + Postgres + Redis, rate limiting, TLS,
> IP-restricted workspace). Everything below is the local dev / single-box
> quickstart.

# Audit Desk — Run Guide (expanded scope)

A full project-funding lifecycle platform: proposals & bids → evaluation →
finance disbursement → monitoring → close-out, with AI flagging, a movable
disbursement bar, two-tier objectives/KPIs, a project timeline, notifications,
and per-member SMTP mail.

## The organization (6 roles)

- **user** — applicant/grantee. Uses the grantee portal only.
- **evaluation** — reviews proposals/bids, runs meetings, decides, handles escalated flags.
- **monitoring** — reviews periodic uploads, runs AI flagging, escalates.
- **finance** — disburses funds, manages the movable usage bar.
- **board** — read-only across the org, can raise flags, posts open bids.
- **super_admin** — roles, forms, report patterns, live sessions, mail config; sees everything.

(`auditor` is kept as an alias of evaluation for backward-compatibility.)

## Two apps, one backend

1. **Grantee portal** (`frontend-portal/`, dev port 5174) — internet-facing.
   My Projects (+ progress upload), Proposals & Bids, My Submissions,
   Double-check, Contact Info, notifications.
2. **Audit workspace** (`frontend/`, served by the backend at :8000) — intranet.
   Division sections are role-gated inside it: Evaluation, Monitoring, Finance,
   Board, Projects, plus the original ops tabs and the super-admin plane.

## First run

```bash
cd backend
python -m venv .venv && . .venv/bin/activate      # (Windows: .venv\Scripts\activate)
pip install -r requirements.txt

# fixed secret so sessions survive restarts
export AUTH_SECRET_KEY="change-me-to-a-long-random-string"   # (PowerShell: $env:AUTH_SECRET_KEY="...")

# create the super-admin + default forms/patterns, and (optionally) demo users
python bootstrap.py root "RootPass1!" root@agency.local --demo
```

`--demo` seeds one user per division (password `Demo1234!`):
`evaluation_lead`, `monitoring_lead`, `finance_lead`, `board_head`, `applicant_demo`.

## Build the frontends

```bash
cd frontend && npm install && npm run build          # served by the backend at /
cd ../frontend-portal && npm install && npm run build # deploy separately (port 5174 in dev)
```

## Start the backend

```bash
cd backend
export AUTH_SECRET_KEY="...same as bootstrap..."
export EMAIL_DEBUG=1          # writes emails to the log instead of sending (dev)
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000 for the workspace; run the portal dev server
(`cd frontend-portal && npm run dev`) for the grantee side, or serve its `dist/`.

## Environment variables

- `AUTH_SECRET_KEY` (required) — JWT signing key; keep it fixed and secret.
- `DATABASE_URL` — defaults to a local SQLite file; set a Postgres URL for prod.
- `EMAIL_DEBUG=1` — print emails to the log instead of sending.
- `COOKIE_INSECURE=1` — allow the auth cookie over plain HTTP (dev only).
- Portal build: `VITE_ADMIN_URL` (workspace URL) and the workspace build's
  `VITE_PORTAL_URL` (portal URL) for cross-app redirects.

## Mail (per-member SMTP)

Super-admin → **Mail Config**: enter a team member's SMTP host/port/username/app-
password. That mailbox sends approvals, meeting invites, disbursement notices and
escalations. Without a config (or with `EMAIL_DEBUG=1`), mail goes to the log.

## The lifecycle at a glance

1. User submits a **proposal**, or offers against a board-posted **bid**.
2. **Evaluation** reviews → schedules a meeting (emails the applicant) → decides.
3. On approval a **project** is created with a movable **usage bar** (default 80%).
4. **User + Evaluation** define **objectives** and, under each, measurable **KPIs**
   (tangible output, target number, deadline, budget ceiling).
5. **Finance** disburses periodically. Crossing the usage threshold **locks** the
   bar until **monitoring + evaluation both re-approve**.
6. User periodically uploads **progress** (narrative + objective ticks + bills).
7. **Monitoring** runs the AI checks — the existing financial engine plus the new
   KPI/schedule engine — and **escalates** important flags to Evaluation, which can
   **call the user in** to present proof.
8. **Close-out**: final report + completion letter PDFs, funds-cleared sign-off,
   project closed. Every step is recorded on the **project timeline**.
