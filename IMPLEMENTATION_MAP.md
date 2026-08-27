# Implementation Map — brief requirement → where it lives

Every numbered objective, scope item, workflow and deliverable from the
project brief, mapped to the exact file, endpoint and UI location.

## Objectives

| # | Brief requirement | Implementation |
|---|---|---|
| 1 | **Document ingestion & extraction** (Excel utilization reports, PDF invoices, scanned receipts via OCR) | `backend/app/extraction/excel_parser.py` (openpyxl, keeps `Sheet!A7:F7` row refs), `pdf_parser.py` (pdfplumber text layer → pypdfium2 + Tesseract OCR fallback, per-field regex, `extraction_confidence`), `normalize.py` (invoice↔expense matching). Exercised for real by `backend/seed.py`: the DB is populated **only** through this pipeline reading generated documents. 4 image-only scanned PDFs go through actual OCR. |
| 2 | **Rule engine, ≥10 configurable compliance rules** | 12 rules in `backend/app/engine/rules.yaml` (thresholds, tolerances, category lists, grace days — all editable, `enabled` toggles). Engine: `backend/app/engine/rules.py`. Catalog API: `GET /api/rules`; UI: **Rule catalog** tab. |
| 3 | **≥3 anomaly detection methods** | 7 in `backend/app/engine/anomalies.py`: A1 duplicate invoices (SHA-256 exact + vendor/amount fuzzy), A2 Benford's Law (χ², project-level), A3 Isolation Forest (scikit-learn, portfolio-wide, feature-z explanations), A4 split-purchase & threshold-shaving, A5 round-number clustering, A6 vendor concentration (HHI), P1 cross-project vendor collusion. |
| 4 | **Risk scoring per submission/project** | `backend/app/engine/risk.py` — documented weighted composite: rule flags ≤60 pts + anomaly flags ≤40 pts, severity weights in module docstring, band thresholds 60/30. Breakdown stored on the submission and shown in the **Risk composition** card. Dismissed flags are excluded → score updates live on review. |
| 5 | **Explainability & traceability** | Every flag: `explanation` (plain language) + `evidence` JSON with workbook row refs and invoice ids. UI links open the actual source PDF (`GET /api/invoices/{id}/file`) and the original workbook (`GET /api/submissions/{id}/source`). Review trail: status/note/reviewer/timestamp on each flag. |
| 6 | **Auditor dashboard: case queue, flag review, report export** | React app `frontend/src/` — `Queue.jsx` (risk-sorted, filter/search), `CaseDetail.jsx` (flags + evidence, confirm/dismiss with notes, budget bars, invoice list with OCR confidence), findings-letter PDF export `GET /api/submissions/{id}/report` (`backend/app/routers/reports.py`). |

## Scope & deliverables

| Brief item | Implementation |
|---|---|
| Synthetic dataset ~50 projects with documents | `backend/datagen/generate.py`: 50 projects × 2 quarters → 100 real `.xlsx` reports + ~1,200 real `.pdf` invoices under `data/docs/`, deterministic (SEED=7). |
| Injected known anomalies | 16 injection types (`INJECTION_PLAN` + collusion + scanned receipts), logged to `data/ground_truth.json`. |
| Evaluation report (precision/recall) | `backend/evaluation/evaluate.py` → `data/evaluation_report.md`: recall 100 % (27/27), precision 71 %, per-detector tables, listed false positives, OCR 4/4. |
| Working web application | FastAPI (`backend/app/main.py`) serving JSON API + built React dashboard from one origin; `Dockerfile`, `run.sh`, `render.yaml`. |
| Tests | `backend/tests/test_platform.py` — 22 tests: rule units, Benford/split/collusion/risk units, API smoke incl. Workflow A case, review round-trip, PDF report, disbursement, NL query. |
| Database | SQLite by default (`backend/app/database.py`), PostgreSQL via `DATABASE_URL` — schema in `backend/app/models.py`. |

## Workflows

| Workflow | Implementation |
|---|---|
| **A — Quarterly submission audit** (duplicate invoice, $9,800 threshold-shave, travel 22 % over, risk High) | Showcase case `PRJ-0142 "Rural Water Access Project" 2025Q2` generated with exactly these injections; audited to **80/100 high**. Flow: Case queue → open case → review flags → notes → `Download findings letter (PDF)`. Orchestration: `backend/app/engine/audit.py`; review endpoint `POST /api/flags/{id}/review`. |
| **B — Portfolio vendor-collusion scan** | `POST /api/portfolio/scan`, alert list `GET /api/portfolio/alerts` (`backend/app/routers/portfolio.py`; detector `vendor_collusion` in `anomalies.py`). UI: **Portfolio scan** tab with SVG vendor–project network graph (`Portfolio.jsx`), invoice evidence table, open-case links. Demo alert: *Meridian Field Services* across PRJ-0108/0115/0130, sequential `MFS-…` numbers, identical template `T-77`. |
| **C — Pre-disbursement check** | `POST /api/projects/{id}/disbursement-check` (`routers/portfolio.py`): utilization of released funds ≥80 % (helper in `rules.py`), no unresolved high flags, reports on time → green/amber/red + reasons, persisted as `TrancheRequest`. UI: **Disbursement check** tab (`Disbursement.jsx`). |
| **D — Natural-language query (stretch)** | `backend/app/routers/query.py`: deterministic parser + optional LLM translation (Anthropic API, only if `ANTHROPIC_API_KEY` set) into a shared QueryIR executed by grounded SQL executors; LLM answers labeled. Handles the brief's exact example (consultant fees >50 % QoQ). UI: **Ask the ledger** tab. |

## Risk cautions from the brief

| Concern | Mitigation |
|---|---|
| Over-flagging / alert fatigue | Detector tuning documented in `evaluation_report.md` (precision raised 33 %→71 % during development); Isolation Forest capped at top-8 portfolio-wide, 1 per submission; statistical flags capped at 40/100 score points. |
| Black-box AI decisions | No flag exists without a human-readable explanation + document evidence; risk breakdown itemized per flag; findings letter marked as machine-assisted draft. |
| Human stays in charge | Confirm/dismiss with notes re-scores immediately; disbursement result is explicitly advisory; LLM (if enabled) only translates queries, never produces figures. |
