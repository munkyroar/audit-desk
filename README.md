# AI Financial Audit Platform — working prototype

Automated first-pass auditing for a project funding agency: ingest grantee
documents, check compliance rules, detect anomalies, score risk, and give a
human auditor an evidence-linked review dashboard.

**Everything in the demo database comes from real document extraction** — the
synthetic generator writes actual `.xlsx` utilization reports and `.pdf`
invoices (including four image-only "scanned receipts" read via Tesseract
OCR), and the seed loads them through the same parsing pipeline a real upload
would use.

---

## Run it

### Option A — Docker (recommended, matches the Render deploy)
```bash
docker build -t audit-platform .
docker run -p 8000:8000 audit-platform
# open http://localhost:8000
```
First boot generates the 50-project dataset and seeds the database (~30 s).

### Option B — local Python (3.11+)
```bash
./run.sh                       # installs deps, seeds if needed, serves :8000
```
OCR for the four scanned receipts needs the Tesseract binary
(`apt install tesseract-ocr` / `brew install tesseract`); without it those four
invoices load with low confidence and everything else still works.

### Deploy
`render.yaml` is a ready Render blueprint (free plan). Any Docker host works:
the container is self-seeding and serves API + dashboard on `$PORT`.

**Putting this on the internet for real use?** See `DEPLOYMENT.md` for the
hardened multi-container stack (nginx + Postgres + Redis, TLS, rate limiting,
brute-force lockout, security headers, encrypted-at-rest mail credentials) --
the single-container path above is fine for a demo, not for production.

### Useful commands
```bash
cd backend
python seed.py                 # regenerate dataset + re-extract + re-audit
python seed.py --keep-data     # re-extract existing documents only
python -m pytest tests/ -q     # 22 tests
python evaluation/evaluate.py  # precision/recall vs injected ground truth
```

---

## What's inside

| Layer | Tech | Where |
|---|---|---|
| API + static dashboard | FastAPI | `backend/app/main.py`, `backend/app/routers/` |
| Database | SQLite via SQLAlchemy (Postgres = set `DATABASE_URL`) | `backend/app/database.py`, `models.py` |
| Document extraction | openpyxl, pdfplumber, Tesseract OCR fallback | `backend/app/extraction/` |
| Rule engine — 12 configurable rules | YAML catalog | `backend/app/engine/rules.yaml`, `rules.py` |
| Anomaly detection — 7 detectors | scikit-learn + statistics | `backend/app/engine/anomalies.py` |
| Risk scoring — documented weighted composite | | `backend/app/engine/risk.py` |
| Synthetic dataset — 50 projects, 100 quarters, ~1,200 real docs, 16 injected fraud/error types | | `backend/datagen/generate.py` |
| Evaluation — precision/recall vs ground truth | | `backend/evaluation/evaluate.py` → `data/evaluation_report.md` |
| Dashboard | React (Vite) | `frontend/src/` |

### Detection methodology (short version)
- **Rules R1–R12** (all thresholds in `rules.yaml`): budget-line overrun,
  ineligible categories, bidding threshold without bid ref, late submission,
  dates outside project/quarter, missing invoice, invoice/report mismatch,
  duplicate invoice number, admin cap, invalid amounts, utilization minimum.
- **Anomaly detectors**: exact + fuzzy duplicate invoices (SHA-256 / renumbered),
  Benford first-digit χ², Isolation Forest over expense features (top-8
  portfolio-wide), split-purchase & threshold-shaving patterns, round-number
  clustering, vendor concentration (HHI), and a cross-project vendor-collusion
  scan (shared vendor + near-sequential invoice numbers + identical template).
- **Risk score** = capped weighted sum of open/confirmed flags
  (rules ≤60 pts, anomalies ≤40 pts; weights documented in `risk.py`).
  Dismissing a flag re-scores the case immediately — the score reflects the
  human review state.
- **Explainability**: every flag stores a plain-language explanation plus
  structured evidence with workbook row refs and invoice PDF links; the
  findings letter and dashboard surface both.

### Evaluation snapshot (seeded dataset, deterministic)
- **Recall 100 %** — 27/27 injected anomalies detected
- **Precision 71 %** overall; rule checks ≈100 %, statistical detectors
  intentionally noisier (Isolation Forest, split/shave) and capped in scoring
- **OCR**: 4/4 scanned receipts extracted with ≥0.6 confidence
- Full tables incl. per-detector false positives: `data/evaluation_report.md`

### The four workflows from the brief
- **A — quarterly audit**: Case queue → `PRJ-0142 · 2025Q2` (Rural Water
  Access Project, risk 80/high) shows the exact story: duplicate invoice under
  two expense heads, a $9,800 purchase just under the $10k bidding threshold,
  and a Travel line 22 % over budget. Review flags, add notes, download the
  findings letter PDF.
- **B — portfolio scan**: Portfolio tab → one alert: *Meridian Field Services*
  billing three unrelated projects with near-sequential invoice numbers and an
  identical template, drawn as a network graph.
- **C — pre-disbursement**: Disbursement tab → green/amber/red with reasons
  (utilization ≥80 % of released funds, unresolved high flags, punctuality).
- **D — natural-language query**: "Ask the ledger" tab. Deterministic parser
  handles the brief's example ("consultant fees grew more than 50 %
  quarter-over-quarter"); with `ANTHROPIC_API_KEY` set, unparsed questions are
  LLM-translated to the same query IR, executed against the database, and
  labeled as LLM-translated. Figures are never generated by the model.

## Configuration
| What | How |
|---|---|
| Rule thresholds / toggles | edit `backend/app/engine/rules.yaml`, then re-audit |
| PostgreSQL instead of SQLite | `export DATABASE_URL=postgresql+psycopg://…` |
| LLM query translation | `export ANTHROPIC_API_KEY=…` (optional) |
| Regenerate demo data | `python backend/seed.py` |

## Honest limitations
- Prototype: role-based logins, account lockout and an append-only audit log are in place, but the log has no viewer or export yet.
- Synthetic documents follow one invoice layout family; real-world extraction
  needs per-format templates or a layout-aware model.
- Statistical detectors trade precision for coverage by design; they are
  capped in the risk score and labeled as signals, not proof.
- The evaluation measures detection of *injected* anomalies — organic-looking
  false positives are listed in the report rather than hidden.
