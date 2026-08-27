"""Anomaly & fraud-pattern detectors.

Six submission-level detectors + one portfolio-level scan. Each returns flag
dicts in the same shape as the rule engine (source="anomaly"|"portfolio"),
always with a plain-language explanation and traceable document references.

Detectors
---------
A1 duplicate_invoices     exact + fuzzy duplicate supporting documents
A2 benford                first-digit distribution vs Benford's Law (chi-square)
A3 isolation_forest       multivariate outlier expenses (scikit-learn)
A4 split_or_shave         purchases split or priced to evade the bidding threshold
A5 round_numbers          unusual clustering of round amounts
A6 vendor_concentration   single vendor dominating quarterly spend (HHI)
P1 vendor_collusion       cross-project shared vendor with sequential invoices
"""
import math
import os
import re
from collections import Counter, defaultdict

import numpy as np

BID_THRESHOLD = 10000.0
BENFORD_P = [math.log10(1 + 1 / d) for d in range(1, 10)]


def _inv_ref(i):
    return {"invoice_id": i.id, "invoice_number": i.invoice_number, "vendor": i.vendor_name,
            "amount": i.amount, "date": str(i.invoice_date), "file": os.path.basename(i.file_path or "")}


def _exp_ref(e):
    return {"expense_id": e.id, "row_ref": e.row_ref, "amount": e.amount,
            "category": e.category, "vendor": e.vendor_name,
            "invoice_ref": e.invoice_ref, "date": str(e.expense_date)}


def _flag(detector, severity, title, explanation, evidence):
    return {"source": "anomaly", "detector": detector, "severity": severity,
            "title": title, "explanation": explanation, "evidence": evidence}


# ── A1: duplicate invoices ────────────────────────────────────────────────────
def duplicate_invoices(invoices):
    flags = []
    by_hash, by_key = defaultdict(list), defaultdict(list)
    for i in invoices:
        if i.sha256:
            by_hash[i.sha256].append(i)
        by_key[(i.vendor_name, round(i.amount or 0, 2))].append(i)

    seen = set()
    for h, group in by_hash.items():
        if len(group) > 1:
            seen.update(x.id for x in group)
            heads = sorted({(e := x).description or "" for x in group})
            flags.append(_flag("duplicate_invoices", "high",
                "Identical invoice document submitted twice",
                f"{len(group)} submitted files are byte-identical (same SHA-256) — the same "
                f"invoice from {group[0].vendor_name} for ${group[0].amount:,.2f} was used to "
                f"support more than one expense entry.",
                {"sha256": h[:12], "invoices": [_inv_ref(x) for x in group]}))
    for (vendor, amt), group in by_key.items():
        group = [g for g in group if g.id not in seen]
        if len(group) > 1 and amt > 0:
            nums = {g.invoice_number for g in group}
            if len(nums) > 1:  # same vendor+amount under different invoice numbers
                flags.append(_flag("duplicate_invoices", "medium",
                    f"Possible duplicate: {vendor} billed ${amt:,.2f} {len(group)} times",
                    f"{len(group)} invoices from {vendor} for the identical amount "
                    f"${amt:,.2f} carry different invoice numbers ({', '.join(sorted(nums))}). "
                    f"This pattern can indicate a re-submitted invoice under a new number.",
                    {"vendor": vendor, "amount": amt, "invoices": [_inv_ref(x) for x in group]}))
    return flags


# ── A2: Benford's Law ─────────────────────────────────────────────────────────
def benford(amounts, min_n=40):
    """Chi-square test of first-digit distribution. Returns (flag|None, stats)."""
    digits = [int(str(abs(a)).lstrip("0.")[0]) for a in amounts
              if a and abs(a) >= 1 and str(abs(a)).lstrip("0.")[:1].isdigit()]
    n = len(digits)
    if n < min_n:
        return None, {"n": n, "skipped": True}
    obs = Counter(digits)
    chi2 = sum((obs.get(d, 0) - BENFORD_P[d - 1] * n) ** 2 / (BENFORD_P[d - 1] * n)
               for d in range(1, 10))
    # chi-square critical values, df=8: 20.09 (p≈0.01), 26.12 (p≈0.001)
    if chi2 > 20.09:
        sev = "high" if chi2 > 26.12 else "medium"
        top = max(range(1, 10), key=lambda d: obs.get(d, 0) / n - BENFORD_P[d - 1])
        flag = _flag("benford", sev, "Amounts deviate from Benford's Law",
            f"The leading digits of {n} amounts differ significantly from the naturally "
            f"expected Benford distribution (χ²={chi2:.1f}, above the 20.09 critical value "
            f"at p≈0.01). Digit '{top}' appears in {obs.get(top,0)/n:.0%} of amounts vs "
            f"{BENFORD_P[top-1]:.0%} expected. Fabricated figures often show this pattern; "
            f"it is a statistical signal, not proof.",
            {"chi2": round(chi2, 2), "n": n,
             "observed_pct": {d: round(obs.get(d, 0) / n * 100, 1) for d in range(1, 10)},
             "expected_pct": {d: round(p * 100, 1) for d, p in enumerate(BENFORD_P, 1)}})
        return flag, {"n": n, "chi2": chi2}
    return None, {"n": n, "chi2": chi2}


# ── A3: Isolation Forest ──────────────────────────────────────────────────────
def isolation_forest(expenses, contamination=0.01, random_state=42):
    """Multivariate outliers over expense features. Fit across the given pool
    (call with the whole portfolio's expenses), returns per-expense flags for
    the most anomalous points with a feature-level explanation."""
    from sklearn.ensemble import IsolationForest

    exp = [e for e in expenses if e.amount and e.amount > 0 and e.expense_date]
    if len(exp) < 50:
        return []
    vendor_count = Counter(e.vendor_name for e in exp)
    cat_mean = defaultdict(list)
    for e in exp:
        cat_mean[e.category].append(e.amount)
    cat_mean = {c: np.mean(v) for c, v in cat_mean.items()}

    feats, names = [], ["log_amount", "day_of_quarter", "is_round_100", "vendor_rarity", "x_category_mean"]
    for e in exp:
        doq = min(92, max(0, (e.expense_date - e.submission.period_start).days)) if e.submission.period_start else 45
        feats.append([
            math.log10(e.amount),
            doq,
            1.0 if e.amount % 100 == 0 else 0.0,
            1.0 / vendor_count[e.vendor_name],
            e.amount / (cat_mean.get(e.category) or e.amount),
        ])
    X = np.array(feats)
    model = IsolationForest(contamination=contamination, random_state=random_state).fit(X)
    scores = model.decision_function(X)          # lower = more anomalous
    pred = model.predict(X)                      # -1 = outlier

    mu, sd = X.mean(axis=0), X.std(axis=0) + 1e-9
    flags, seen_subs = [], set()
    for idx in np.argsort(scores):
        if pred[idx] != -1 or len(flags) >= 8:      # top-8 portfolio-wide: triage capacity
            continue
        e = exp[idx]
        if e.submission_id in seen_subs:            # at most one IF flag per submission
            continue
        seen_subs.add(e.submission_id)
        z = (X[idx] - mu) / sd
        drivers = [f"{names[j].replace('_',' ')} ({'high' if z[j]>0 else 'low'}, z={z[j]:+.1f})"
                   for j in np.argsort(-np.abs(z))[:2]]
        flags.append(_flag("isolation_forest", "medium",
            f"Statistically unusual expense: {e.description}",
            f"'{e.description}' (${e.amount:,.2f}, {e.vendor_name}, {e.expense_date}) is an "
            f"outlier across the portfolio (Isolation Forest score {scores[idx]:.3f}; "
            f"~{contamination:.0%} most unusual). Main drivers: {'; '.join(drivers)}. "
            f"Statistical signal for review, not proof of wrongdoing.",
            {"expense": _exp_ref(e), "score": round(float(scores[idx]), 4),
             "feature_z": {n: round(float(v), 2) for n, v in zip(names, z)},
             "submission_id": e.submission_id}))
    return flags


# ── A4: split purchases & threshold shaving ───────────────────────────────────
def split_or_shave(invoices, threshold=BID_THRESHOLD, shave_pct=5):
    flags = []
    # shaving: single invoice within shave_pct below threshold
    for i in invoices:
        if i.amount and threshold * (1 - shave_pct / 100) <= i.amount < threshold:
            flags.append(_flag("split_or_shave", "medium",
                f"Purchase priced just under the ${threshold:,.0f} bidding threshold",
                f"Invoice {i.invoice_number} from {i.vendor_name} is ${i.amount:,.2f} — within "
                f"{shave_pct}% below the ${threshold:,.0f} competitive-bidding threshold. "
                f"Pricing just under approval limits is a known evasion pattern.",
                {"invoice": _inv_ref(i), "threshold": threshold}))
    # splitting: same vendor, short window, substantial parts each under threshold,
    # combined just over it (the classic evasion shape; wide sums are normal trade)
    part_min, window_days, sum_cap = threshold * 0.3, 7, threshold * 1.5
    by_vendor = defaultdict(list)
    for i in invoices:
        if i.amount and part_min <= i.amount < threshold and i.invoice_date:
            by_vendor[i.vendor_name].append(i)
    for vendor, items in by_vendor.items():
        items.sort(key=lambda x: x.invoice_date)
        i0 = 0
        for i1 in range(len(items)):
            while (items[i1].invoice_date - items[i0].invoice_date).days > window_days:
                i0 += 1
            group = items[i0:i1 + 1]
            total = sum(g.amount for g in group)
            if len(group) >= 2 and threshold <= total <= sum_cap:
                flags.append(_flag("split_or_shave", "high",
                    f"Possible split purchase: {vendor}",
                    f"{len(group)} purchases from {vendor} within {window_days} days "
                    f"({group[0].invoice_date} → {group[-1].invoice_date}) total "
                    f"${total:,.2f} — individually under the ${threshold:,.0f} bidding "
                    f"threshold but ${total - threshold:,.2f} above it combined. Splitting "
                    f"orders to stay under approval limits requires review.",
                    {"vendor": vendor, "total": round(total, 2),
                     "invoices": [_inv_ref(g) for g in group]}))
                i0 = i1 + 1  # avoid overlapping duplicates
                break
    return flags


# ── A5: round-number clustering ───────────────────────────────────────────────
def round_numbers(expenses, expect=0.11, min_n=12):
    amts = [e.amount for e in expenses if e.amount and e.amount >= 100]
    n = len(amts)
    if n < min_n:
        return None
    r = sum(1 for a in amts if a % 100 == 0)
    p = r / n
    sd = math.sqrt(expect * (1 - expect) / n)
    z = (p - expect) / sd
    if z > 3:
        rows = [e for e in expenses if e.amount and e.amount >= 100 and e.amount % 100 == 0]
        return _flag("round_numbers", "medium" if z < 5 else "high",
            "Unusual clustering of round amounts",
            f"{r} of {n} expenses ({p:.0%}) are exact multiples of $100, vs ~{expect:.0%} "
            f"expected in genuine transaction data (z={z:.1f}). Estimated or invented "
            f"figures tend to be round.",
            {"round_count": r, "n": n, "share_pct": round(p * 100, 1), "z": round(z, 1),
             "examples": [_exp_ref(e) for e in rows[:8]]})
    return None


# ── A6: vendor concentration ──────────────────────────────────────────────────
def vendor_concentration(expenses, hhi_threshold=0.5, min_total=5000):
    tot = defaultdict(float)
    for e in expenses:
        if e.amount and e.amount > 0:
            tot[e.vendor_name] += e.amount
    total = sum(tot.values())
    if total < min_total or len(tot) < 2:
        return None
    shares = {v: a / total for v, a in tot.items()}
    hhi = sum(s * s for s in shares.values())
    top_v, top_s = max(shares.items(), key=lambda kv: kv[1])
    if hhi > hhi_threshold:
        return _flag("vendor_concentration", "medium",
            f"Spending concentrated in one vendor: {top_v}",
            f"{top_v} received {top_s:.0%} of this quarter's spend "
            f"(${tot[top_v]:,.0f} of ${total:,.0f}; HHI={hhi:.2f} above the "
            f"{hhi_threshold} review threshold). Heavy reliance on a single vendor "
            f"raises procurement-fairness and kickback risk.",
            {"vendor": top_v, "share_pct": round(top_s * 100, 1), "hhi": round(hhi, 2),
             "vendor_totals": {v: round(a, 2) for v, a in sorted(tot.items(), key=lambda kv: -kv[1])[:6]}})
    return None


# ── P1: cross-project vendor collusion (Workflow B) ───────────────────────────
def _num_tail(inv_no):
    m = re.search(r"(\d+)\s*$", inv_no or "")
    return int(m.group(1)) if m else None


def vendor_collusion(all_invoices, min_projects=3, seq_gap=5):
    """Same vendor across >= min_projects with near-sequential invoice numbers
    and identical layout (template fingerprint)."""
    by_vendor = defaultdict(list)
    for inv, project in all_invoices:                 # (Invoice, Project)
        by_vendor[inv.vendor_name].append((inv, project))
    alerts = []
    for vendor, rows in by_vendor.items():
        projects = {p.id for _, p in rows}
        if len(projects) < min_projects:
            continue
        tails = sorted([(t, inv, p) for inv, p in rows
                        if (t := _num_tail(inv.invoice_number)) is not None],
                       key=lambda x: x[0])
        chain = []
        for k in range(len(tails)):
            if chain and tails[k][0] - chain[-1][0] > seq_gap:
                if len({p.id for _, _, p in chain}) >= min_projects:
                    break
                chain = []
            chain.append(tails[k])
        chain_projects = {p.id for _, _, p in chain}
        templates = {inv.template_id for _, inv, _ in chain}
        if len(chain_projects) >= min_projects and len(chain) >= min_projects:
            same_tpl = len(templates) == 1
            sev = "high" if same_tpl else "medium"
            pj = sorted({p.code for _, _, p in chain})
            alerts.append({
                "source": "portfolio", "detector": "vendor_collusion", "severity": sev,
                "title": f"Vendor collusion pattern: {vendor} across {len(chain_projects)} projects",
                "explanation":
                    f"{vendor} billed {len(chain_projects)} unrelated projects "
                    f"({', '.join(pj)}) with near-sequential invoice numbers "
                    f"({chain[0][1].invoice_number} → {chain[-1][1].invoice_number})"
                    + (" and identical invoice formatting" if same_tpl else "")
                    + ". Sequential numbering across separate grantees suggests the vendor "
                      "has few or no other customers — a known collusion/shell-vendor pattern.",
                "evidence": {
                    "vendor": vendor,
                    "projects": pj,
                    "identical_template": same_tpl,
                    "invoices": [dict(_inv_ref(inv), project=p.code, submission_id=inv.submission_id)
                                 for _, inv, p in chain],
                    "graph": {
                        "nodes": [{"id": vendor, "type": "vendor"}] +
                                 [{"id": c, "type": "project"} for c in pj],
                        "edges": [{"from": vendor, "to": p.code,
                                   "label": inv.invoice_number} for _, inv, p in chain],
                    },
                },
            })
    return alerts


# ── submission-level runner ───────────────────────────────────────────────────
def run_submission_detectors(sub):
    """A1, A4, A5, A6 + A2 on this submission's amounts (A2 also runs
    project-wide in audit.py where there is more data; A3 runs portfolio-wide)."""
    flags = []
    flags += duplicate_invoices(list(sub.invoices))
    flags += split_or_shave(list(sub.invoices))
    rn = round_numbers(list(sub.expenses))
    if rn:
        flags.append(rn)
    vc = vendor_concentration(list(sub.expenses))
    if vc:
        flags.append(vc)
    return flags
