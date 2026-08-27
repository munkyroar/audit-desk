"""Workflow B (portfolio-level fraud scan) and Workflow C (pre-disbursement check)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..engine import audit
from ..engine.rules import load_catalog, utilization_check
from ..serialize import flag_out

router = APIRouter(prefix="/api")


@router.post("/portfolio/scan")
def run_scan(db: Session = Depends(get_db)):
    alerts = audit.audit_portfolio(db)
    return {"alerts_raised": len(alerts), "alerts": [flag_out(a) for a in alerts]}


@router.get("/portfolio/alerts")
def alerts(db: Session = Depends(get_db)):
    rows = (db.query(models.Flag)
              .filter(models.Flag.source == "portfolio",
                      models.Flag.submission_id.is_(None))
              .order_by(models.Flag.created_at.desc()).all())
    return [flag_out(a) for a in rows]


@router.post("/projects/{pid}/disbursement-check")
def disbursement_check(pid: int, amount: float | None = None,
                       db: Session = Depends(get_db)):
    p = db.get(models.Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    cat = load_catalog()
    min_util = cat.get("R12", {}).get("params", {}).get("min_utilization_pct", 80)
    grace = cat.get("R4", {}).get("params", {}).get("grace_days", 30)

    util = utilization_check(p, p.submissions, min_util)
    open_high = [f for s in p.submissions for f in s.flags
                 if f.status == "open" and f.severity == "high"]
    late = [s.quarter for s in p.submissions
            if (s.submitted_at - s.period_end).days > grace]

    checks = {
        "utilization": {"value_pct": round(util, 1), "required_pct": min_util,
                        "pass": util >= min_util},
        "unresolved_high_flags": {"count": len(open_high), "pass": len(open_high) == 0,
                                  "flags": [flag_out(f) for f in open_high[:6]]},
        "reports_on_time": {"late_quarters": late, "pass": not late},
    }
    reasons = []
    if not checks["utilization"]["pass"]:
        reasons.append(f"Utilization {util:.0f}% is below the required {min_util}% of released funds.")
    if not checks["unresolved_high_flags"]["pass"]:
        reasons.append(f"{len(open_high)} unresolved high-severity flag(s) on this project.")
    if not checks["reports_on_time"]["pass"]:
        reasons.append(f"Late report(s): {', '.join(late)}.")
    if not reasons:
        reasons.append("All pre-disbursement checks passed.")

    if checks["unresolved_high_flags"]["pass"] and checks["utilization"]["pass"] and checks["reports_on_time"]["pass"]:
        rec = "green"
    elif open_high or util < min_util * 0.6:
        rec = "red"
    else:
        rec = "amber"

    row = models.TrancheRequest(project_id=p.id, requested_amount=amount or 0,
                                recommendation=rec, reasons=reasons, checks=checks)
    db.add(row); db.commit()
    return {"id": row.id, "project_code": p.code, "project_name": p.name,
            "recommendation": rec, "reasons": reasons, "checks": checks,
            "note": "Advisory only — the finance officer makes the final decision."}
