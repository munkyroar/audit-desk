"""Evaluate detection quality against the injected ground truth.

Matching unit: (project, quarter, detector-family). A ground-truth injection is
recalled if any flag of an acceptable detector exists on that project+quarter.
A flag is a true positive if a ground-truth injection of a mapped type exists
on its project+quarter; otherwise it counts as a false positive.

Writes data/evaluation_report.md and prints a summary table.
`scanned_receipt` entries are excluded from precision/recall (they are a
pipeline-capability check, reported separately as OCR success).
"""
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.database import SessionLocal, BASE_DIR  # noqa: E402
from app import models  # noqa: E402

DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(BASE_DIR), "data"))

GT_TO_DETECTORS = {
    "dup_invoice_exact": {"duplicate_invoices", "R9"},
    "dup_invoice_renumbered": {"duplicate_invoices"},
    "threshold_shave": {"split_or_shave"},
    "split_purchase": {"split_or_shave"},
    "budget_overrun": {"R1"},
    "ineligible": {"R2"},
    "no_bid": {"R3"},
    "late_submission": {"R4"},
    "outside_period": {"R5"},
    "missing_invoice": {"R7"},
    "amount_mismatch": {"R8"},
    "admin_cap": {"R10"},
    "round_numbers": {"round_numbers"},
    "benford": {"benford"},
    "collusion": {"vendor_collusion"},
    "iforest_outlier": {"isolation_forest"},
}
DET_TO_GT = defaultdict(set)
for g, dets in GT_TO_DETECTORS.items():
    for d in dets:
        DET_TO_GT[d].add(g)


def run():
    db = SessionLocal()
    with open(os.path.join(DATA_DIR, "ground_truth.json")) as f:
        gts = [g for g in json.load(f) if g["type"] != "scanned_receipt"]
    scans = [g for g in json.load(open(os.path.join(DATA_DIR, "ground_truth.json")))
             if g["type"] == "scanned_receipt"]

    flags = (db.query(models.Flag, models.Submission, models.Project)
               .join(models.Submission, models.Flag.submission_id == models.Submission.id)
               .join(models.Project, models.Submission.project_id == models.Project.id)
               .all())
    flag_keys = [(f.detector, p.code, s.quarter) for f, s, p in flags]
    collusion_vendor = next((g["detail"].get("vendor") for g in gts if g["type"] == "collusion"), None)

    f_ev, gt_invnos = {}, defaultdict(set)
    for g in gts:
        no = (g.get("detail") or {}).get("invoice_number")
        if no:
            gt_invnos[(g["project"], g["quarter"])].add(no)
    for f, s, p in flags:
        if f.detector == "isolation_forest":
            e = (f.evidence or {}).get("expense", {})
            f_ev[(f.detector, p.code, s.quarter)] = (e.get("vendor"), e.get("invoice_ref"))

    gt_index = defaultdict(set)          # (project, quarter) -> {gt types}
    for g in gts:
        gt_index[(g["project"], g["quarter"])].add(g["type"])

    gt_by_project = defaultdict(set)      # cumulative rules (R1) match project-wide
    for g in gts:
        gt_by_project[g["project"]].add(g["type"])

    per_det = defaultdict(lambda: {"tp": 0, "fp": 0})
    fp_examples = defaultdict(list)
    for det, code, q in flag_keys:
        if det not in DET_TO_GT:          # detectors with no injected counterpart
            continue
        scope = gt_by_project.get(code, set()) if det == "R1" else gt_index.get((code, q), set())
        hit = bool(DET_TO_GT[det] & scope)
        if not hit and det == "isolation_forest":
            # credit IF when the specific expense it flagged is itself an injected row
            v, ref = f_ev.get((det, code, q), (None, None))
            hit = (("collusion" in scope and v == collusion_vendor)
                   or ref in gt_invnos.get((code, q), set()))
        if hit:
            per_det[det]["tp"] += 1
        else:
            per_det[det]["fp"] += 1
            if len(fp_examples[det]) < 4:
                fp_examples[det].append(f"{code} {q}")

    recall_rows, missed = [], []
    per_type = defaultdict(lambda: {"hit": 0, "n": 0})
    for g in gts:
        dets = GT_TO_DETECTORS[g["type"]]
        hit = any(d in dets and c == g["project"] and
                  (q == g["quarter"] or g["type"] == "budget_overrun")
                  for d, c, q in flag_keys)
        per_type[g["type"]]["n"] += 1
        per_type[g["type"]]["hit"] += 1 if hit else 0
        if not hit:
            missed.append(g)

    # OCR capability
    ocr_ok = 0
    for s in scans:
        inv = (db.query(models.Invoice)
                 .filter(models.Invoice.invoice_number == s["detail"]["invoice_number"]).first())
        if inv and inv.extraction_confidence >= 0.6:
            ocr_ok += 1

    tot_tp = sum(v["tp"] for v in per_det.values())
    tot_fp = sum(v["fp"] for v in per_det.values())
    tot_hit = sum(v["hit"] for v in per_type.values())
    tot_n = sum(v["n"] for v in per_type.values())
    micro_p = tot_tp / (tot_tp + tot_fp) if tot_tp + tot_fp else 0
    micro_r = tot_hit / tot_n if tot_n else 0

    lines = ["# Evaluation Report — detection vs injected anomalies\n",
             f"Ground-truth injections evaluated: **{tot_n}**  ·  "
             f"Micro precision **{micro_p:.0%}**  ·  Micro recall **{micro_r:.0%}**\n",
             "## Recall by injected anomaly type\n",
             "| Injected type | Detected | Recall |", "|---|---|---|"]
    for t, v in sorted(per_type.items()):
        lines.append(f"| {t} | {v['hit']}/{v['n']} | {v['hit']/v['n']:.0%} |")
    lines += ["\n## Precision by detector (flag-level)\n",
              "| Detector | TP | FP | Precision |", "|---|---|---|---|"]
    for d, v in sorted(per_det.items()):
        pr = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else 0
        ex = f" — e.g. {', '.join(fp_examples[d])}" if v["fp"] else ""
        lines.append(f"| {d} | {v['tp']} | {v['fp']} | {pr:.0%}{ex} |")
    lines += ["\n## Missed injections\n"]
    lines += ([f"- {m['project']} {m['quarter']}: **{m['type']}** {m['detail']}" for m in missed]
              or ["- none"])
    lines += [f"\n## OCR capability\n\nScanned receipts parsed with ≥0.6 confidence: "
              f"**{ocr_ok}/{len(scans)}**\n",
              "## Notes\n",
              "- Unsupervised detectors (Isolation Forest, Benford, round-number, vendor "
              "concentration) are expected to trade precision for coverage; they are capped "
              "in the risk score and marked as statistical signals in every explanation.",
              "- False positives listed above are counted against synthetic ground truth "
              "only; some may still be legitimately review-worthy patterns that arose "
              "by chance in generated data."]
    out = os.path.join(DATA_DIR, "evaluation_report.md")
    with open(out, "w") as f:
        f.write("\n".join(lines))
    print(f"micro precision {micro_p:.0%}  micro recall {micro_r:.0%}  "
          f"(TP={tot_tp} FP={tot_fp}, {tot_hit}/{tot_n} injections recalled, "
          f"OCR {ocr_ok}/{len(scans)}) → {out}")
    db.close()
    return micro_p, micro_r


if __name__ == "__main__":
    run()
