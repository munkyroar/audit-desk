"""Risk scoring — documented methodology.

score = min(100, rule_component + anomaly_component)

Rule component (cap 60): sum of severity weights over OPEN/CONFIRMED rule flags
    high=22, medium=10, low=4
Anomaly component (cap 40): sum of severity weights over anomaly flags
    high=18, medium=9, low=3

Dismissed flags are excluded, so the score reflects the auditor's review state
(human-in-the-loop). Bands: high >= 60, medium >= 30, else low.

The full component breakdown is stored on the submission (`risk_breakdown`)
so the score is explainable — every point traces to specific flags.
"""

RULE_W = {"high": 22, "medium": 10, "low": 4}
ANOM_W = {"high": 18, "medium": 9, "low": 3}
RULE_CAP, ANOM_CAP = 60, 40


def score_submission(flags):
    rule_pts, anom_pts, items = 0.0, 0.0, []
    for f in flags:
        status = f.get("status", "open") if isinstance(f, dict) else f.status
        if status == "dismissed":
            continue
        src = f["source"] if isinstance(f, dict) else f.source
        sev = f["severity"] if isinstance(f, dict) else f.severity
        det = f["detector"] if isinstance(f, dict) else f.detector
        title = f["title"] if isinstance(f, dict) else f.title
        w = (RULE_W if src == "rule" else ANOM_W).get(sev, 0)
        if src == "rule":
            rule_pts += w
        else:
            anom_pts += w
        items.append({"detector": det, "title": title, "severity": sev,
                      "source": src, "points": w})

    rule_c = min(RULE_CAP, rule_pts)
    anom_c = min(ANOM_CAP, anom_pts)
    total = round(min(100.0, rule_c + anom_c), 1)
    band = "high" if total >= 60 else "medium" if total >= 30 else "low"
    return total, band, {
        "rule_component": rule_c, "rule_points_raw": rule_pts, "rule_cap": RULE_CAP,
        "anomaly_component": anom_c, "anomaly_points_raw": anom_pts, "anomaly_cap": ANOM_CAP,
        "weights": {"rule": RULE_W, "anomaly": ANOM_W},
        "items": sorted(items, key=lambda x: -x["points"]),
    }
