"""Parse an Excel utilization report into structured expense rows.

Expected layout (produced by grantees / the synthetic generator):
  Sheet 'Utilization', header row 5:
  Date | Category | Description | Vendor | Invoice Ref | Amount (USD)

Each parsed row keeps a `row_ref` (sheet + row number) so every downstream
flag can point back to the exact cell range in the source workbook.
"""
import datetime as dt

from openpyxl import load_workbook

HEADER_ROW = 5
SHEET = "Utilization"


def _to_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
            try:
                return dt.datetime.strptime(v.strip(), fmt).date()
            except ValueError:
                pass
    return None


def _to_amount(v):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace("$", "").replace(",", "").strip())
        except ValueError:
            return None
    return None


def parse_utilization_report(path):
    """Returns (meta, rows). rows: list of dicts with row_ref traceability."""
    wb = load_workbook(path, data_only=True)
    ws = wb[SHEET] if SHEET in wb.sheetnames else wb.active
    meta = {
        "project": str(ws.cell(2, 2).value or ""),
        "quarter": str(ws.cell(3, 2).value or ""),
    }
    rows = []
    r = HEADER_ROW + 1
    while True:
        vals = [ws.cell(r, c).value for c in range(1, 7)]
        if all(v in (None, "") for v in vals):
            break
        rows.append({
            "row_ref": f"{ws.title}!A{r}:F{r}",
            "expense_date": _to_date(vals[0]),
            "category": str(vals[1] or "").strip(),
            "description": str(vals[2] or "").strip(),
            "vendor_name": str(vals[3] or "").strip(),
            "invoice_ref": str(vals[4] or "").strip(),
            "amount": _to_amount(vals[5]),
        })
        r += 1
    return meta, rows
