"""Rule engine.

Loads the configurable catalog from rules.yaml and evaluates one submission.
Every emitted flag carries:
  - a human-readable `explanation`
  - structured `evidence` with traceable refs (expense ids + workbook row, invoice ids + PDF path)
"""
import os
from collections import defaultdict

import yaml

RULES_PATH = os.path.join(os.path.dirname(__file__), "rules.yaml")


def load_catalog():
    with open(RULES_PATH) as f:
        cat = yaml.safe_load(f)
    return {r["id"]: r for r in cat["rules"] if r.get("enabled", True)}


def _flag(rule, title, explanation, evidence):
    return {
        "source": "rule", "detector": rule["id"], "severity": rule["severity"],
        "title": f"{rule['id']} · {title}", "explanation": explanation, "evidence": evidence,
    }


def _exp_ref(e):
    return {"expense_id": e.id, "row_ref": e.row_ref, "amount": e.amount,
            "category": e.category, "vendor": e.vendor_name, "date": str(e.expense_date)}


def _inv_ref(i):
    return {"invoice_id": i.id, "invoice_number": i.invoice_number, "vendor": i.vendor_name,
            "amount": i.amount, "date": str(i.invoice_date), "file": os.path.basename(i.file_path or "")}


def evaluate_submission(sub, project, prior_expenses, budget_lines, catalog=None):
    """Evaluate all enabled rules for one submission.

    prior_expenses: expenses from earlier submissions of the same project
                    (needed for cumulative budget-line checks).
    Returns a list of flag dicts.
    """
    cat = catalog or load_catalog()
    flags = []
    expenses = list(sub.expenses)
    invoices = list(sub.invoices)
    inv_by_id = {i.id: i for i in invoices}

    # R1 — cumulative budget line overrun
    if "R1" in cat:
        r = cat["R1"]; tol = r["params"]["tolerance_pct"] / 100.0
        approved = {b.category: b.approved_amount for b in budget_lines}
        cum = defaultdict(float)
        for e in prior_expenses:
            cum[e.category] += e.amount
        for e in expenses:
            cum[e.category] += e.amount
        for cat_name, spent in cum.items():
            ap = approved.get(cat_name)
            if ap and spent > ap * (1 + tol):
                over = (spent / ap - 1) * 100
                cur = [e for e in expenses if e.category == cat_name]
                flags.append(_flag(r, f"{cat_name} budget line exceeded",
                    f"Cumulative {cat_name} spend is ${spent:,.0f} against an approved line of "
                    f"${ap:,.0f} — {over:.0f}% over (tolerance {r['params']['tolerance_pct']}%). "
                    f"{len(cur)} expense line(s) in this quarter contribute to the overrun.",
                    {"category": cat_name, "approved": ap, "cumulative_spent": round(spent, 2),
                     "over_pct": round(over, 1), "expenses": [_exp_ref(e) for e in cur[:10]]}))

    # R2 — ineligible categories
    if "R2" in cat:
        r = cat["R2"]; ok = set(r["params"]["eligible_categories"])
        for e in expenses:
            if e.category not in ok:
                flags.append(_flag(r, f"Ineligible category '{e.category}'",
                    f"'{e.description}' (${e.amount:,.2f}, {e.expense_date}) is charged to "
                    f"'{e.category}', which is not an eligible category under the grant conditions. "
                    f"Source: utilization report row {e.row_ref}.",
                    {"expense": _exp_ref(e), "eligible": sorted(ok)}))

    # R3 — procurement threshold without bid reference
    if "R3" in cat:
        r = cat["R3"]; th = r["params"]["threshold"]
        for i in invoices:
            if i.amount is not None and i.amount >= th and not i.bid_ref:
                flags.append(_flag(r, "Purchase at/above bidding threshold without bid reference",
                    f"Invoice {i.invoice_number} from {i.vendor_name} for ${i.amount:,.2f} meets the "
                    f"${th:,.0f} competitive-bidding threshold but carries no bid reference.",
                    {"invoice": _inv_ref(i), "threshold": th}))

    # R4 — late submission
    if "R4" in cat:
        r = cat["R4"]; grace = r["params"]["grace_days"]
        if sub.submitted_at and sub.period_end:
            late = (sub.submitted_at - sub.period_end).days - grace
            if late > 0:
                flags.append(_flag(r, "Report submitted late",
                    f"The {sub.quarter} report was submitted on {sub.submitted_at}, "
                    f"{late} day(s) past the {grace}-day grace window after period end "
                    f"({sub.period_end}).",
                    {"submitted_at": str(sub.submitted_at), "period_end": str(sub.period_end),
                     "days_late_beyond_grace": late}))

    # R5 / R6 — dates outside project period / reporting quarter
    for e in expenses:
        if not e.expense_date:
            continue
        if "R5" in cat and (e.expense_date < project.start_date or e.expense_date > project.end_date):
            r = cat["R5"]
            flags.append(_flag(r, "Expense outside project period",
                f"'{e.description}' is dated {e.expense_date}, outside the project period "
                f"{project.start_date} → {project.end_date}. Source row {e.row_ref}.",
                {"expense": _exp_ref(e), "project_period": [str(project.start_date), str(project.end_date)]}))
        elif "R6" in cat and e.expense_date > sub.period_end:
            r = cat["R6"]
            flags.append(_flag(r, "Expense dated after reporting period",
                f"'{e.description}' is dated {e.expense_date}, after the {sub.quarter} "
                f"period end ({sub.period_end}) it was claimed in. Source row {e.row_ref}.",
                {"expense": _exp_ref(e), "period_end": str(sub.period_end)}))

    # R7 — missing supporting invoice
    if "R7" in cat:
        r = cat["R7"]; mn = r["params"]["min_amount"]
        for e in expenses:
            if e.amount is not None and e.amount >= mn and not e.matched_invoice_id:
                flags.append(_flag(r, "No supporting invoice found",
                    f"Reported expense '{e.description}' (${e.amount:,.2f}, ref '{e.invoice_ref}') "
                    f"exceeds the ${mn:,.0f} documentation threshold but no matching invoice "
                    f"was found among the {len(invoices)} submitted documents.",
                    {"expense": _exp_ref(e), "min_amount": mn}))

    # R8 — invoice/report amount mismatch
    if "R8" in cat:
        r = cat["R8"]; tol = r["params"]["tolerance_pct"] / 100.0
        for e in expenses:
            i = inv_by_id.get(e.matched_invoice_id)
            if i and i.amount and abs(i.amount - e.amount) > tol * max(i.amount, e.amount):
                flags.append(_flag(r, "Reported amount differs from invoice",
                    f"Row {e.row_ref} reports ${e.amount:,.2f} but matched invoice "
                    f"{i.invoice_number} shows ${i.amount:,.2f} "
                    f"(difference ${abs(i.amount - e.amount):,.2f}).",
                    {"expense": _exp_ref(e), "invoice": _inv_ref(i)}))

    # R9 — duplicate invoice number within project (current submission scope)
    if "R9" in cat:
        r = cat["R9"]; seen = defaultdict(list)
        for i in invoices:
            seen[(i.vendor_name, i.invoice_number)].append(i)
        for (vendor, num), group in seen.items():
            if num and len(group) > 1:
                flags.append(_flag(r, f"Invoice number {num} used {len(group)} times",
                    f"Invoice number {num} from {vendor} appears {len(group)} times in this "
                    f"submission. Each expense may only be supported by a unique invoice.",
                    {"invoices": [_inv_ref(i) for i in group]}))

    # R10 — admin cap
    if "R10" in cat:
        r = cat["R10"]; cap = r["params"]["cap_pct"]
        total = sum(e.amount for e in expenses) or 1.0
        admin = sum(e.amount for e in expenses if e.category == "Admin")
        share = admin / total * 100
        if share > cap:
            flags.append(_flag(r, "Admin/overhead cap exceeded",
                f"Admin costs are ${admin:,.0f} — {share:.1f}% of quarterly spend, above the "
                f"{cap}% cap.",
                {"admin": round(admin, 2), "total": round(total, 2), "share_pct": round(share, 1), "cap_pct": cap}))

    # R11 — invalid amounts
    if "R11" in cat:
        r = cat["R11"]
        for e in expenses:
            if e.amount is None or e.amount <= 0:
                flags.append(_flag(r, "Zero or negative amount",
                    f"Row {e.row_ref} ('{e.description}') has an invalid amount "
                    f"({e.amount}). Amounts must be positive.",
                    {"expense": _exp_ref(e)}))

    return flags


def utilization_check(project, submissions, min_pct):
    """Helper for R12 / Workflow C: utilization of budget released so far.

    Prototype convention: each quarter releases an equal tranche of total budget
    over the project duration; utilization = reported spend / released amount.
    """
    subs = [s for s in submissions if s.status != "draft"]
    if not subs:
        return 0.0
    total_q = max(1, round((project.end_date - project.start_date).days / 91))
    released = project.total_budget * min(len(subs), total_q) / total_q
    spent = sum(e.amount for s in subs for e in s.expenses if e.amount and e.amount > 0)
    return (spent / released * 100) if released else 0.0
