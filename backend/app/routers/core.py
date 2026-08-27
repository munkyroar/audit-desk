"""Core API: dashboard summary, auditor case queue, submission detail,
flag review (human-in-the-loop), re-audit, rule catalog, source documents."""
import datetime as dt
import os
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models
from ..database import DATA_ROOT, get_db
from ..engine import audit, rules
from ..serialize import flag_out, submission_detail, submission_row

router = APIRouter(prefix="/api")

FRIENDLY_ANOMALY_NAMES = {
    "duplicate_invoices": "Duplicate invoices",
    "benford": "Suspicious number patterns",
    "isolation_forest": "Unusual expenses",
    "split_or_shave": "Threshold evasion",
    "round_numbers": "Suspiciously round amounts",
    "vendor_concentration": "Vendor concentration",
    "vendor_collusion": "Vendor collusion",
}


def friendly_detector_name(det):
    """Rule codes (R1, R9...) borrow their name straight from rules.yaml --
    one source of truth, no duplication. Anomaly detector codes aren't in
    that file, so they get a small hardcoded plain-English map instead."""
    if det in FRIENDLY_ANOMALY_NAMES:
        return FRIENDLY_ANOMALY_NAMES[det]
    cat = rules.load_catalog()
    if det in cat:
        return cat[det]["name"]
    return det


@router.get("/summary")
def summary(db: Session = Depends(get_db)):
    subs = db.query(models.Submission).all()
    flags = db.query(models.Flag).all()
    return {
        "projects": db.query(models.Project).count(),
        "submissions": len(subs),
        "open_flags": sum(1 for f in flags if f.status == "open"),
        "confirmed_flags": sum(1 for f in flags if f.status == "confirmed"),
        "dismissed_flags": sum(1 for f in flags if f.status == "dismissed"),
        "high_risk": sum(1 for s in subs if s.risk_band == "high"),
        "medium_risk": sum(1 for s in subs if s.risk_band == "medium"),
        "portfolio_alerts": sum(1 for f in flags if f.source == "portfolio"
                                and f.submission_id is None),
    }


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    """Everything the overview page needs in one call: stat cards, a weekly
    trend series (grouped by submission date, since audits arrive in batches
    per quarter rather than daily), top flag categories, pass rate by sector,
    and the most recent submissions/flags. Real Q1-vs-Q2 deltas back the
    trend arrows on the stat cards -- not decorative, our own generator
    concentrates injected anomalies in Q2, so Q2 genuinely should look worse."""
    subs = db.query(models.Submission).all()
    open_flags = [f for f in db.query(models.Flag).all() if f.status == "open"]
    total = len(subs) or 1

    pass_n = sum(1 for s in subs if s.risk_band == "low")
    pass_rate = round(pass_n / total * 100, 1)
    avg_risk = round(sum(s.risk_score for s in subs) / total, 1)

    def band_pct(q, band):
        qs = [s for s in subs if s.quarter == q]
        return round(sum(1 for s in qs if s.risk_band == band) / len(qs) * 100, 1) if qs else 0.0

    def avg_score(q):
        qs = [s for s in subs if s.quarter == q]
        return round(sum(s.risk_score for s in qs) / len(qs), 1) if qs else 0.0

    quarters = sorted({s.quarter for s in subs})
    deltas = {}
    if len(quarters) >= 2:
        q1, q2 = quarters[0], quarters[-1]
        sub_ids_q1 = {s.id for s in subs if s.quarter == q1}
        sub_ids_q2 = {s.id for s in subs if s.quarter == q2}
        flags_q1 = sum(1 for f in open_flags if f.submission_id in sub_ids_q1)
        flags_q2 = sum(1 for f in open_flags if f.submission_id in sub_ids_q2)
        deltas = {"flags_delta": flags_q2 - flags_q1,
                  "pass_rate_delta": round(band_pct(q2, "low") - band_pct(q1, "low"), 1),
                  "risk_score_delta": round(avg_score(q2) - avg_score(q1), 1),
                  "from_quarter": q1, "to_quarter": q2}

    flags_by_sub = Counter(f.submission_id for f in open_flags if f.submission_id)
    weekly_subs, weekly_flags = defaultdict(int), defaultdict(int)
    for s in subs:
        if s.submitted_at:
            wk = s.submitted_at - dt.timedelta(days=s.submitted_at.weekday())
            weekly_subs[wk] += 1
            weekly_flags[wk] += flags_by_sub.get(s.id, 0)
    trend = [{"period": wk.strftime("%b %d"), "submissions": weekly_subs[wk], "flags": weekly_flags[wk]}
             for wk in sorted(weekly_subs)]

    det_counts = Counter(f.detector for f in open_flags)
    total_open = len(open_flags) or 1
    flag_categories = [{"name": friendly_detector_name(d), "count": c, "pct": round(c / total_open * 100, 1)}
                       for d, c in det_counts.most_common(6)]

    sector_subs = defaultdict(list)
    for s in subs:
        sector_subs[s.project.sector].append(s)
    sector_rates = sorted(
        [{"sector": sec, "pass_pct": round(sum(1 for s in ss if s.risk_band == "low") / len(ss) * 100, 1),
          "n": len(ss)} for sec, ss in sector_subs.items()],
        key=lambda x: -x["pass_pct"])

    recent_subs = sorted(subs, key=lambda s: s.submitted_at or dt.date.min, reverse=True)[:14]
    recent_flags = sorted(open_flags, key=lambda f: f.created_at or dt.datetime.min, reverse=True)[:6]
    recent_flags_out = []
    for f in recent_flags:
        row = flag_out(f)
        if f.submission_id:
            s = db.get(models.Submission, f.submission_id)
            row.update(project_code=s.project.code, quarter=s.quarter)
        recent_flags_out.append(row)

    return {
        "total_submissions": len(subs), "active_flags": len(open_flags),
        "pass_rate_pct": pass_rate, "avg_risk_score": avg_risk, "deltas": deltas,
        "trend": trend, "flag_categories": flag_categories, "sector_pass_rates": sector_rates[:6],
        "recent_submissions": [submission_row(s) for s in recent_subs],
        "recent_flags": recent_flags_out,
        "generated_at": dt.datetime.utcnow().isoformat(),
    }


@router.get("/submissions")
def list_submissions(band: str | None = None, status: str | None = None,
                     q: str | None = None, db: Session = Depends(get_db)):
    subs = db.query(models.Submission).all()
    if band:
        subs = [s for s in subs if s.risk_band == band]
    if status:
        subs = [s for s in subs if s.status == status]
    if q:
        ql = q.lower()
        subs = [s for s in subs if ql in s.project.code.lower()
                or ql in s.project.name.lower()]
    subs.sort(key=lambda s: (-s.risk_score, s.project.code, s.quarter))
    return [submission_row(s) for s in subs]


@router.get("/submissions/{sid}")
def get_submission(sid: int, db: Session = Depends(get_db)):
    s = db.get(models.Submission, sid)
    if not s:
        raise HTTPException(404, "submission not found")
    return submission_detail(s)


class Review(BaseModel):
    action: str                     # confirm | dismiss | reopen
    note: str | None = None
    reviewer: str = "auditor"


@router.post("/flags/{fid}/review")
def review_flag(fid: int, body: Review, db: Session = Depends(get_db)):
    f = db.get(models.Flag, fid)
    if not f:
        raise HTTPException(404, "flag not found")
    if body.action not in {"confirm", "dismiss", "reopen"}:
        raise HTTPException(422, "action must be confirm, dismiss or reopen")
    f.status = {"confirm": "confirmed", "dismiss": "dismissed", "reopen": "open"}[body.action]
    f.review_note = body.note
    f.reviewed_by = body.reviewer
    f.reviewed_at = dt.datetime.utcnow()
    if f.submission_id:
        s = db.get(models.Submission, f.submission_id)
        audit.rescore(db, s)                    # dismissals lower the risk score
        s.status = "in_review"
    db.commit()
    out = flag_out(f)
    if f.submission_id:
        out["submission_risk"] = {"score": s.risk_score, "band": s.risk_band,
                                  "breakdown": s.risk_breakdown}
    return out


@router.post("/submissions/{sid}/reaudit")
def reaudit(sid: int, db: Session = Depends(get_db)):
    s = db.get(models.Submission, sid)
    if not s:
        raise HTTPException(404, "submission not found")
    audit.audit_submission(db, s)
    db.commit()
    return submission_detail(s)


@router.get("/rules")
def rule_catalog():
    return list(rules.load_catalog().values())


@router.get("/projects")
def projects(db: Session = Depends(get_db)):
    out = []
    for p in db.query(models.Project).order_by(models.Project.code).all():
        subs = sorted(p.submissions, key=lambda s: s.quarter)
        out.append({"id": p.id, "code": p.code, "name": p.name, "sector": p.sector,
                    "total_budget": p.total_budget,
                    "max_risk": max((s.risk_score for s in subs), default=0),
                    "open_flags": sum(1 for s in subs for f in s.flags if f.status == "open"),
                    "quarters": [s.quarter for s in subs]})
    return out


@router.get("/invoices/{iid}/file")
def invoice_file(iid: int, db: Session = Depends(get_db)):
    i = db.get(models.Invoice, iid)
    path = os.path.join(DATA_ROOT, i.file_path) if i and i.file_path else None
    if not path or not os.path.exists(path):
        raise HTTPException(404, "invoice file not found")
    return FileResponse(path, media_type="application/pdf",
                        filename=os.path.basename(path))


@router.get("/submissions/{sid}/source")
def submission_source(sid: int, db: Session = Depends(get_db)):
    s = db.get(models.Submission, sid)
    path = os.path.join(DATA_ROOT, s.excel_path) if s and s.excel_path else None
    if not path or not os.path.exists(path):
        raise HTTPException(404, "utilization report not found")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"{s.project.code}_{s.quarter}_utilization.xlsx")
