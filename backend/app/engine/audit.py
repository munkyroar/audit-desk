"""Audit orchestration service.

audit_submission(db, sub)  → rules + per-submission anomaly detectors + risk
audit_portfolio(db)        → portfolio-wide detectors (Isolation Forest across
                             all expenses, project-level Benford, vendor
                             collusion scan) + re-score affected submissions
"""
from sqlalchemy.orm import Session

from .. import models
from . import anomalies, rules
from .risk import score_submission


def _persist(db: Session, sub, flag_dicts, wipe_sources=None):
    if wipe_sources:
        (db.query(models.Flag)
           .filter(models.Flag.submission_id == sub.id,
                   models.Flag.source.in_(wipe_sources),
                   models.Flag.status == "open")           # keep reviewed flags
           .delete(synchronize_session=False))
    for f in flag_dicts:
        db.add(models.Flag(project_id=sub.project_id, submission_id=sub.id, **f))


def rescore(db: Session, sub):
    flags = db.query(models.Flag).filter(models.Flag.submission_id == sub.id).all()
    sub.risk_score, sub.risk_band, sub.risk_breakdown = score_submission(flags)
    if sub.status == "pending":
        sub.status = "audited"


def audit_submission(db: Session, sub, catalog=None):
    project = sub.project
    prior = [e for s in project.submissions if s.quarter < sub.quarter for e in s.expenses]
    blines = project.budget_lines
    flags = rules.evaluate_submission(sub, project, prior, blines, catalog)
    flags += anomalies.run_submission_detectors(sub)
    _persist(db, sub, flags, wipe_sources=["rule", "anomaly"])
    db.flush()
    rescore(db, sub)


def audit_portfolio(db: Session):
    """Cross-cutting detectors. Returns list of portfolio alert Flag rows."""
    subs = db.query(models.Submission).all()

    # A2 at project level (more samples → more statistical power)
    for p in db.query(models.Project).all():
        amounts = [e.amount for s in p.submissions for e in s.expenses if e.amount]
        flag, _ = anomalies.benford(amounts)
        if flag and p.submissions:
            latest = max(p.submissions, key=lambda s: s.quarter)
            exists = (db.query(models.Flag)
                        .filter(models.Flag.submission_id == latest.id,
                                models.Flag.detector == "benford").count())
            if not exists:
                _persist(db, latest, [flag])

    # A3 portfolio-wide Isolation Forest
    all_exp = [e for s in subs for e in s.expenses]
    if_flags = anomalies.isolation_forest(all_exp)
    by_sub = {}
    for f in if_flags:
        by_sub.setdefault(f["evidence"]["submission_id"], []).append(f)
    for sid, fl in by_sub.items():
        sub = db.get(models.Submission, sid)
        old = (db.query(models.Flag)
                 .filter(models.Flag.submission_id == sid,
                         models.Flag.detector == "isolation_forest",
                         models.Flag.status == "open"))
        old.delete(synchronize_session=False)
        _persist(db, sub, fl)

    # P1 vendor collusion
    pairs = [(i, s.project) for s in subs for i in s.invoices]
    alerts = anomalies.vendor_collusion(pairs)
    (db.query(models.Flag)
       .filter(models.Flag.source == "portfolio", models.Flag.status == "open")
       .delete(synchronize_session=False))
    rows = []
    for a in alerts:
        first_sub = a["evidence"]["invoices"][0]["submission_id"]
        pid = db.get(models.Submission, first_sub).project_id
        row = models.Flag(project_id=pid, submission_id=None, **a)
        db.add(row)
        rows.append(row)
        # attach a linked copy to each involved submission so it affects risk
        for sid in {i["submission_id"] for i in a["evidence"]["invoices"]}:
            s = db.get(models.Submission, sid)
            _persist(db, s, [dict(a, evidence=dict(a["evidence"], parent="portfolio"))])
    db.flush()
    for s in subs:
        rescore(db, s)
    db.commit()
    return rows
