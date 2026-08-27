"""Parse a project spending-detail Excel sheet into structured spend rows.

Unlike the quarterly utilization report (fixed layout, header on row 5), a
grantee's spending sheet is freeform, so this parser is tolerant: it scans the
first ~15 rows for a header row containing recognisable column names, then maps
each following row by fuzzy column name. Recognised columns (any casing, spaces
or underscores):

  phase        -> Phase / Ph / Stage
  category     -> Category / Head / Type      (HR, Tech, Hardware, ...)
  description  -> Description / Item / Details / Particulars
  vendor       -> Vendor / Supplier / Payee
  amount       -> Amount / Cost / Spend / Value / Total   (required)
  date         -> Date / Spent On / When

Every row keeps a `row_ref` (sheet + row number) for traceability, mirroring the
utilization parser so the timeline can point back to the exact cell range.
"""
import datetime as dt

from openpyxl import load_workbook


_ALIASES = {
    "phase": {"phase", "ph", "stage"},
    "category": {"category", "cat", "head", "type", "budgethead", "spendhead"},
    "description": {"description", "item", "details", "particulars", "desc", "narration"},
    "vendor": {"vendor", "supplier", "payee", "paidto", "merchant"},
    "amount": {"amount", "cost", "spend", "spent", "value", "total", "amountusd", "price"},
    "date": {"date", "spenton", "when", "paidon", "txndate", "transactiondate"},
}


def _norm(s):
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


def _to_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d %b %Y", "%b %d, %Y"):
            try:
                return dt.datetime.strptime(v.strip(), fmt).date()
            except ValueError:
                pass
    return None


def _to_amount(v):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        cleaned = (v.replace("$", "").replace("Rs", "").replace("PKR", "")
                   .replace(",", "").strip())
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None


def _find_header(ws, scan_rows=15):
    """Return (header_row_index, {field: col_index}) or (None, {})."""
    for r in range(1, scan_rows + 1):
        mapping = {}
        for c in range(1, ws.max_column + 1):
            key = _norm(ws.cell(r, c).value)
            if not key:
                continue
            for field, names in _ALIASES.items():
                if key in names and field not in mapping:
                    mapping[field] = c
        # a valid header needs at least amount + one of category/description
        if "amount" in mapping and ("category" in mapping or "description" in mapping):
            return r, mapping
    return None, {}


def parse_spending_sheet(path):
    """Returns (meta, rows). Raises ValueError if no usable header is found."""
    wb = load_workbook(path, data_only=True)
    ws = wb.active
    header_row, cols = _find_header(ws)
    if not header_row:
        raise ValueError("could not find a header row with an Amount column and a "
                         "Category or Description column")
    rows = []
    r = header_row + 1
    blanks = 0
    while r <= ws.max_row and blanks < 3:
        def cell(field):
            ci = cols.get(field)
            return ws.cell(r, ci).value if ci else None

        amount = _to_amount(cell("amount"))
        desc = str(cell("description") or "").strip()
        cat = str(cell("category") or "").strip()
        if amount is None and not desc and not cat:
            blanks += 1
            r += 1
            continue
        blanks = 0
        rows.append({
            "row_ref": f"{ws.title}!{r}",
            "phase_name": str(cell("phase") or "").strip(),
            "category_name": cat,
            "description": desc,
            "vendor": str(cell("vendor") or "").strip(),
            "amount": amount or 0.0,
            "spent_on": _to_date(cell("date")),
        })
        r += 1
    meta = {"sheet": ws.title, "header_row": header_row, "columns": list(cols.keys())}
    return meta, rows
