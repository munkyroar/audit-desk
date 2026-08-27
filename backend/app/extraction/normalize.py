"""Match extracted invoices to reported expense rows (entity matching).

Pass 1: exact invoice-number match (expense.invoice_ref == invoice.invoice_number).
Pass 2: vendor + amount within 1% + date within 7 days.
Unmatched expenses above the documentation threshold are later flagged by R7.
"""


def match_invoices(expenses, invoices):
    by_num = {}
    for inv in invoices:
        if inv.invoice_number:
            by_num.setdefault(inv.invoice_number, []).append(inv)

    used = set()
    for e in expenses:
        cands = [i for i in by_num.get(e.invoice_ref, []) if i.id not in used]
        if cands:
            e.matched_invoice_id = cands[0].id
            used.add(cands[0].id)

    for e in expenses:
        if e.matched_invoice_id:
            continue
        for i in invoices:
            if i.id in used or not (i.amount and e.amount):
                continue
            same_vendor = (i.vendor_name or "").lower() == (e.vendor_name or "").lower()
            close_amt = abs(i.amount - e.amount) <= 0.01 * max(i.amount, e.amount)
            close_date = (i.invoice_date and e.expense_date and
                          abs((i.invoice_date - e.expense_date).days) <= 7)
            if same_vendor and close_amt and close_date:
                e.matched_invoice_id = i.id
                used.add(i.id)
                break
    return expenses
