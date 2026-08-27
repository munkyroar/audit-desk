"""End-to-end seed: dataset → extraction → database → audit.

Important: the database is populated ONLY through the extraction pipeline
(Excel parser + PDF/OCR parser + matcher) reading the generated documents —
the same code path a real upload would take. Nothing is loaded "directly"
from the generator, so extraction quality is genuinely exercised.
"""
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.database import Base, engine, SessionLocal, BASE_DIR, DATA_ROOT  # noqa: E402
from app import models  # noqa: E402
from app.extraction.excel_parser import parse_utilization_report  # noqa: E402
from app.extraction.pdf_parser import extract_invoice  # noqa: E402
from app.extraction.normalize import match_invoices  # noqa: E402
from app.engine.audit import audit_submission, audit_portfolio  # noqa: E402
from app.engine.rules import load_catalog  # noqa: E402

DATA_DIR = os.environ.get("DATA_DIR", DATA_ROOT)


def main(regenerate=True):
    t0 = time.time()
    if regenerate or not os.path.exists(os.path.join(DATA_DIR, "projects.json")):
        from datagen.generate import generate
        generate()

    db_path = os.path.join(BASE_DIR, "audit.db")
    if os.path.exists(db_path):
        os.remove(db_path)
    Base.metadata.create_all(engine)
    db = SessionLocal()

    with open(os.path.join(DATA_DIR, "projects.json")) as f:
        projects = json.load(f)

    n_inv = n_exp = n_ocr = 0
    for pj in projects:
        p = models.Project(code=pj["code"], name=pj["name"], sector=pj["sector"],
                           program=pj["program"], total_budget=pj["total_budget"],
                           start_date=dt.date.fromisoformat(pj["start_date"]),
                           end_date=dt.date.fromisoformat(pj["end_date"]))
        db.add(p); db.flush()
        for cat, amt in pj["budget_lines"].items():
            db.add(models.BudgetLine(project_id=p.id, category=cat, approved_amount=amt))

        for sm in pj["submissions"]:
            qdir = os.path.join(DATA_DIR, sm["dir"])
            xls = os.path.join(qdir, "utilization.xlsx")
            sub = models.Submission(
                project_id=p.id, quarter=sm["quarter"],
                period_start=dt.date.fromisoformat(sm["period_start"]),
                period_end=dt.date.fromisoformat(sm["period_end"]),
                submitted_at=dt.date.fromisoformat(sm["submitted_at"]),
                excel_path=os.path.relpath(xls, DATA_DIR))
            db.add(sub); db.flush()

            # — extraction pipeline —
            _, rows = parse_utilization_report(xls)
            for r in rows:
                db.add(models.ReportedExpense(submission_id=sub.id, **r))
            for fn in sorted(os.listdir(qdir)):
                if not fn.endswith(".pdf"):
                    continue
                data = extract_invoice(os.path.join(qdir, fn))
                data["file_path"] = os.path.relpath(data["file_path"], DATA_DIR)
                n_ocr += 1 if data["ocr_used"] else 0
                db.add(models.Invoice(submission_id=sub.id, **data))
            db.flush()
            match_invoices(list(sub.expenses), list(sub.invoices))
            n_inv += len(sub.invoices); n_exp += len(sub.expenses)
    db.commit()

    # — audit —
    catalog = load_catalog()
    subs = db.query(models.Submission).order_by(models.Submission.quarter).all()
    for sub in subs:
        audit_submission(db, sub, catalog)
    db.commit()
    alerts = audit_portfolio(db)

    n_flags = db.query(models.Flag).count()
    high = db.query(models.Submission).filter(models.Submission.risk_band == "high").count()
    print(f"seeded: {len(projects)} projects, {len(subs)} submissions, {n_exp} expenses, "
          f"{n_inv} invoices ({n_ocr} via OCR), {n_flags} flags, "
          f"{len(alerts)} portfolio alerts, {high} high-risk submissions "
          f"in {time.time()-t0:.1f}s")
    db.close()


if __name__ == "__main__":
    main(regenerate="--keep-data" not in sys.argv)
