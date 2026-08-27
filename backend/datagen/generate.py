"""Synthetic dataset generator.

Produces, on disk (data/):
  docs/<PRJ>/<QUARTER>/utilization.xlsx   real Excel utilization reports
  docs/<PRJ>/<QUARTER>/inv_*.pdf          real PDF invoices (a few image-only "scans")
  projects.json                           project master data + budget lines
  ground_truth.json                       injected anomalies (for evaluation)

Baseline amounts are lognormal (naturally Benford-conforming), vendors have
per-vendor invoice counters and layout templates. ~half of projects are clean
(for false-positive analysis); the rest receive 1–2 injected anomaly types.
PRJ-0142 ("Rural Water Access Project") reproduces Workflow A from the brief.
Deterministic under SEED.
"""
import datetime as dt
import io
import json
import os
import random
import shutil

from openpyxl import Workbook
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

SEED = 7
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data"))
DOCS = os.path.join(DATA_DIR, "docs")

QUARTERS = [("2025Q1", dt.date(2025, 1, 1), dt.date(2025, 3, 31)),
            ("2025Q2", dt.date(2025, 4, 1), dt.date(2025, 6, 30))]
CATEGORIES = ["Personnel", "Equipment", "Travel", "Supplies", "Consultants", "Training", "Construction", "Admin"]
SECTORS = ["Water & Sanitation", "Public Health", "Education", "Agriculture", "Renewable Energy",
           "Rural Infrastructure", "Digital Inclusion", "Disaster Resilience"]
NAME_A = ["Rural", "Community", "Regional", "Integrated", "Sustainable", "Coastal", "Highland", "Urban"]
NAME_B = ["Water Access", "Health Outreach", "Literacy", "Irrigation", "Solar Grid", "Road Rehabilitation",
          "Skills Training", "Flood Resilience", "Nutrition", "Sanitation"]
VENDOR_POOL = {
    "Personnel": ["Payroll Bureau Ltd", "StaffLine HR"],
    "Equipment": ["Apex Equipment Co", "Northfield Machinery", "Delta Instruments", "Crescent Tech Supply"],
    "Travel": ["Transit Travel Agency", "RoadStar Logistics", "Horizon Travels"],
    "Supplies": ["Unity Office Supplies", "GreenLeaf Traders", "Metro Wholesale", "Sunrise Stationers"],
    "Consultants": ["Beacon Advisory", "Clearwater Consulting", "Stratum Partners"],
    "Training": ["LearnWell Institute", "Capacity Builders Org"],
    "Construction": ["Solid Ground Builders", "Keystone Construction", "Rivera Civil Works"],
    "Admin": ["CityLink Utilities", "PrimeNet ISP", "Sentinel Insurance"],
}
COLLUSION_VENDOR = "Meridian Field Services"
DESC = {
    "Personnel": ["Field officer salaries", "Site supervisor stipend", "Data clerk wages"],
    "Equipment": ["Water testing kit", "Solar pump unit", "Laptop workstation", "Generator set", "Survey instruments"],
    "Travel": ["Field visit fuel & lodging", "Team travel to district sites", "Vehicle hire for outreach"],
    "Supplies": ["Office consumables", "Training materials print run", "Safety gear procurement", "Pipe fittings"],
    "Consultants": ["Baseline survey consultant", "M&E specialist fees", "Engineering design review"],
    "Training": ["Community workshop batch", "Technician certification course"],
    "Construction": ["Borehole drilling milestone", "Storage tank foundation", "Distribution line works"],
    "Admin": ["Office rent & utilities", "Internet & communications", "Insurance premium"],
}

rng = random.Random(SEED)
_vendor_counter = {}
_vendor_template = {}
_gt = []
_scan_budget = 4  # number of image-only "scanned" invoices across the dataset


def vendor_next_invno(vendor):
    if vendor not in _vendor_counter:
        _vendor_counter[vendor] = rng.randint(100, 4000)
        _vendor_template[vendor] = f"T-{rng.randint(1, 60):02d}"
    # legit vendors serve many customers, so numbers seen by any one grantee
    # jump in large gaps; only the collusion vendor is near-sequential
    _vendor_counter[vendor] += rng.randint(7, 60)
    prefix = "".join(w[0] for w in vendor.split()[:3]).upper()
    return f"{prefix}-{_vendor_counter[vendor]:04d}", _vendor_template[vendor]


def lognormal_amount(cat):
    mu, sigma = {"Personnel": (8.3, 0.4), "Equipment": (7.6, 0.9), "Travel": (6.6, 0.7),
                 "Supplies": (6.2, 0.8), "Consultants": (7.9, 0.6), "Training": (7.0, 0.6),
                 "Construction": (8.6, 0.8), "Admin": (6.4, 0.5)}[cat]
    return round(rng.lognormvariate(mu, sigma), 2)


# ── invoice PDF rendering ─────────────────────────────────────────────────────
def _draw_invoice(c, x0, y0, fields, template):
    styles = {  # small per-template layout differences => layout fingerprint
        0: ("Helvetica-Bold", 20, 0), 1: ("Times-Bold", 19, 12), 2: ("Courier-Bold", 17, 24),
    }
    fam, size, off = styles[hash(template) % 3]
    c.setFont(fam, size); c.drawString(x0, y0, "INVOICE")
    c.setFont("Helvetica", 11)
    y = y0 - 36 - off
    for label, val in fields:
        c.drawString(x0, y, f"{label}: {val}")
        y -= 18
    c.setFont("Helvetica", 8)
    c.drawString(x0, 60, f"Generated for audit-prototype synthetic dataset · Form {template}")


def write_invoice_pdf(path, vendor, invno, date, amount, desc, project_name,
                      template, bid_ref=None, scanned=False):
    fields = [("Vendor", vendor), ("Invoice No", invno), ("Date", date.isoformat()),
              ("Bill To", project_name), ("Description", desc),
              ("Amount Due", f"${amount:,.2f}")]
    if bid_ref:
        fields.append(("Bid Ref", bid_ref))
    if not scanned:
        c = canvas.Canvas(path, pagesize=LETTER, invariant=1)  # deterministic bytes
        _draw_invoice(c, 72, 700, fields, template)
        c.save()
        return
    # "scanned receipt": rasterize the content to an image-only PDF (OCR path)
    from PIL import Image, ImageDraw, ImageFont
    try:
        font_b = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44)
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 26)
    except OSError:
        font_b = font = ImageFont.load_default()
    img = Image.new("RGB", (1240, 900), "#f4f2ec")
    d = ImageDraw.Draw(img)
    d.text((90, 60), "INVOICE", font=font_b, fill="#222")
    y = 170
    for label, val in fields + [("", f"Form {template}")]:
        d.text((90, y), f"{label}: {val}" if label else val, font=font, fill="#222")
        y += 52
    buf = io.BytesIO(); img.save(buf, format="PNG"); buf.seek(0)
    from reportlab.lib.utils import ImageReader
    c = canvas.Canvas(path, pagesize=LETTER, invariant=1)
    c.drawImage(ImageReader(buf), 36, 240, width=540, height=390)
    c.save()


# ── excel writing ─────────────────────────────────────────────────────────────
def write_excel(path, project_name, quarter, rows):
    wb = Workbook(); ws = wb.active; ws.title = "Utilization"
    ws.cell(1, 1, "Quarterly Utilization Report")
    ws.cell(2, 1, "Project"); ws.cell(2, 2, project_name)
    ws.cell(3, 1, "Quarter"); ws.cell(3, 2, quarter)
    for c, h in enumerate(["Date", "Category", "Description", "Vendor", "Invoice Ref", "Amount (USD)"], 1):
        ws.cell(5, c, h)
    for r, row in enumerate(rows, 6):
        ws.cell(r, 1, row["date"].isoformat()); ws.cell(r, 2, row["category"])
        ws.cell(r, 3, row["desc"]); ws.cell(r, 4, row["vendor"])
        ws.cell(r, 5, row["invno"]); ws.cell(r, 6, row["amount"])
    wb.save(path)


def gt(project, quarter, type_, detail):
    _gt.append({"project": project, "quarter": quarter, "type": type_, "detail": detail})


# ── expense factory ───────────────────────────────────────────────────────────
def make_expense(pstart, pend, qstart, qend, cat=None, vendor=None, amount=None,
                 date=None, desc=None, bid_ref=None, make_pdf=True, scanned=False,
                 invno=None, template=None, pdf_amount=None):
    cat = cat or rng.choices(CATEGORIES, weights=[22, 14, 12, 16, 10, 8, 12, 6])[0]
    vendor = vendor or rng.choice(VENDOR_POOL[cat])
    if invno is None:
        invno, template = vendor_next_invno(vendor)
    amount = amount if amount is not None else lognormal_amount(cat)
    if amount >= 10000 and bid_ref is None:
        bid_ref = f"BID-{rng.randint(1000, 9999)}"      # legit big buys carry a bid ref
    date = date or qstart + dt.timedelta(days=rng.randint(0, (qend - qstart).days))
    desc = desc or rng.choice(DESC[cat])
    return {"date": date, "category": cat, "desc": desc, "vendor": vendor,
            "invno": invno, "amount": amount, "bid_ref": bid_ref,
            "make_pdf": make_pdf, "scanned": scanned, "template": template,
            "pdf_amount": pdf_amount if pdf_amount is not None else amount}


# ── injection helpers (each returns extra/modified rows and logs ground truth) ─
def inject(kind, rows, prj, quarter, qstart, qend, pstart, pend, budget_lines):
    global _scan_budget
    E = lambda **kw: make_expense(pstart, pend, qstart, qend, **kw)
    if kind == "dup_invoice_exact":
        base = E(cat="Equipment"); dup = dict(base)
        dup["category"], dup["desc"] = "Supplies", base["desc"] + " (restated)"
        rows += [base, dup]
        gt(prj, quarter, kind, {"invoice_number": base["invno"], "amount": base["amount"]})
    elif kind == "dup_invoice_renumbered":
        a = E(cat="Consultants"); b = dict(a)
        b["invno"] = a["invno"][:-1] + ("7" if a["invno"][-1] != "7" else "3")
        b["date"] = a["date"] + dt.timedelta(days=rng.randint(3, 12))
        rows += [a, b]
        gt(prj, quarter, kind, {"vendor": a["vendor"], "amount": a["amount"]})
    elif kind == "threshold_shave":
        amt = 9800.0 if prj == "PRJ-0142" else round(rng.uniform(9500, 9990), 2)
        r = E(cat="Equipment", amount=amt, desc="Water pump & control unit")
        rows.append(r)
        gt(prj, quarter, kind, {"invoice_number": r["invno"], "amount": amt})
    elif kind == "split_purchase":
        vendor = rng.choice(VENDOR_POOL["Equipment"])
        d0 = qstart + dt.timedelta(days=rng.randint(5, 60))
        parts = []
        for k in range(3):
            r = E(cat="Equipment", vendor=vendor, amount=round(rng.uniform(3400, 4700), 2),
                  date=d0 + dt.timedelta(days=k * rng.randint(1, 3)))
            rows.append(r); parts.append(r["invno"])
        gt(prj, quarter, kind, {"vendor": vendor, "invoices": parts})
    elif kind == "budget_overrun":
        # implemented by tightening the approved Travel line after totals are known
        ratio = 1.22 if prj == "PRJ-0142" else round(rng.uniform(1.15, 1.35), 2)
        rows.append(E(cat="Travel"))                      # ensure travel activity this quarter
        gt(prj, quarter, kind, {"category": "Travel", "target_ratio": ratio})
    elif kind == "ineligible":
        r = E(cat="Supplies", desc="Staff entertainment dinner", amount=round(rng.uniform(600, 1800), 2))
        r["category"] = "Entertainment"
        rows.append(r)
        gt(prj, quarter, kind, {"description": r["desc"], "amount": r["amount"]})
    elif kind == "no_bid":
        r = E(cat="Construction", amount=round(rng.uniform(12000, 26000), 2), bid_ref="")
        r["bid_ref"] = None
        rows.append(r)
        gt(prj, quarter, kind, {"invoice_number": r["invno"], "amount": r["amount"]})
    elif kind == "missing_invoice":
        r = E(cat="Consultants", amount=round(rng.uniform(1400, 4800), 2), make_pdf=False)
        r["invno"] = f"MISSING-{rng.randint(100,999)}"
        rows.append(r)
        gt(prj, quarter, kind, {"invoice_ref": r["invno"], "amount": r["amount"]})
    elif kind == "amount_mismatch":
        r = E(cat="Supplies", amount=round(rng.uniform(900, 3200), 2))
        r["pdf_amount"] = round(r["amount"] * rng.uniform(1.06, 1.16), 2)
        rows.append(r)
        gt(prj, quarter, kind, {"invoice_number": r["invno"], "reported": r["amount"],
                                "invoice_amount": r["pdf_amount"]})
    elif kind == "admin_cap":
        total = sum(r["amount"] for r in rows) or 30000
        need = total * rng.uniform(0.22, 0.28) - sum(r["amount"] for r in rows if r["category"] == "Admin")
        while need > 300:
            amt = round(min(need, rng.uniform(800, 2600)), 2)
            rows.append(E(cat="Admin", amount=amt)); need -= amt
        gt(prj, quarter, kind, {})
    elif kind == "round_numbers":
        for r in rows:
            if rng.random() < 0.55 and r["amount"] > 200:
                r["amount"] = r["pdf_amount"] = float(int(r["amount"] // 100) * 100) or 100.0
        rows.append(E(cat="Supplies", amount=2500.0))
        gt(prj, quarter, kind, {})
    elif kind == "benford":
        for _ in range(60):   # fabricated figures avoiding small leading digits
            rows.append(E(cat="Supplies", amount=round(rng.uniform(4000, 9999), 2),
                          desc="Community kit distribution batch"))
        gt(prj, quarter, kind, {})
    elif kind == "late_submission":
        gt(prj, quarter, kind, {})       # handled at submission meta level
    elif kind == "outside_period":
        r = E(cat="Equipment", date=pstart - dt.timedelta(days=rng.randint(20, 90)))
        rows.append(r)
        gt(prj, quarter, kind, {"date": r["date"].isoformat(), "invoice_number": r["invno"]})
    elif kind == "iforest_outlier":
        r = E(cat="Consultants", vendor="Stratum Partners",
              amount=round(rng.uniform(43000, 52000), 2), date=qend,
              desc="Endline evaluation consultancy")
        rows.append(r)
        gt(prj, quarter, kind, {"invoice_number": r["invno"], "amount": r["amount"]})
    return rows


INJECTION_PLAN = [
    "dup_invoice_exact", "dup_invoice_renumbered", "threshold_shave", "split_purchase",
    "budget_overrun", "ineligible", "no_bid", "missing_invoice", "amount_mismatch",
    "admin_cap", "round_numbers", "benford", "late_submission", "outside_period",
    "iforest_outlier",
]


def generate(n_projects=50):
    if os.path.exists(DOCS):
        shutil.rmtree(DOCS)
    os.makedirs(DOCS, exist_ok=True)
    global _scan_budget
    projects = []
    codes = [f"PRJ-{101 + i:04d}" for i in range(n_projects)]
    dirty = set(rng.sample([c for c in codes if c != "PRJ-0142"], k=18))
    collusion_trio = rng.sample(sorted(set(codes) - dirty - {"PRJ-0142"}), 3)
    plan_iter = iter(INJECTION_PLAN * 3)

    coll_counter = 1040   # sequential numbers for the collusion vendor
    for idx, code in enumerate(codes):
        name = ("Rural Water Access Project" if code == "PRJ-0142"
                else f"{rng.choice(NAME_A)} {rng.choice(NAME_B)} Project {idx+1:02d}")
        sector = "Water & Sanitation" if code == "PRJ-0142" else rng.choice(SECTORS)
        start = dt.date(2024, rng.choice([7, 8, 9, 10]), rng.randint(1, 28))
        end = dt.date(2026, rng.choice([6, 9, 12]), 28)
        # 1) build rows + injections for both quarters first
        quarter_rows, subs_meta, overrun_ratio = {}, [], None
        for quarter, qs, qe in QUARTERS:
            rows = [make_expense(start, end, qs, qe) for _ in range(rng.randint(8, 15))]
            # legit flow: repeat purchases from one vendor are spaced out
            # (bundled otherwise); split-purchase injections violate this
            last_seen = {}
            for r in sorted(rows, key=lambda x: x["date"]):
                prev = last_seen.get(r["vendor"])
                if prev is not None and abs((r["date"] - prev).days) < 12:
                    nd = prev + dt.timedelta(days=rng.randint(12, 20))
                    if nd <= qe:
                        r["date"] = nd
                    else:                                  # no room: use another vendor
                        pool = [v for v in VENDOR_POOL[r["category"]] if v != r["vendor"]]
                        if pool:
                            r["vendor"] = rng.choice(pool)
                            r["invno"], r["template"] = vendor_next_invno(r["vendor"])
                        p2 = last_seen.get(r["vendor"])
                        if p2 is not None and abs((r["date"] - p2).days) < 12:
                            r["date"] = max(qs, p2 - dt.timedelta(days=rng.randint(12, 20)))
                last_seen[r["vendor"]] = r["date"]
            submitted = qe + dt.timedelta(days=rng.randint(5, 25))
            kinds = []
            if code == "PRJ-0142" and quarter == "2025Q2":
                kinds = ["dup_invoice_exact", "threshold_shave", "budget_overrun"]
            elif code in dirty and quarter == "2025Q2":
                kinds = [next(plan_iter)]
                if rng.random() < 0.4:
                    kinds.append(next(plan_iter))
            for k in kinds:
                rows = inject(k, rows, code, quarter, qs, qe, start, end, {})
                if k == "late_submission":
                    submitted = qe + dt.timedelta(days=rng.randint(50, 75))
                if k == "budget_overrun":
                    overrun_ratio = _gt[-1]["detail"]["target_ratio"]
            if code in collusion_trio and quarter == "2025Q2":
                for _ in range(2):
                    invno = f"MFS-{coll_counter:04d}"; coll_counter += rng.randint(1, 2)
                    rows.append(make_expense(start, end, qs, qe, cat="Supplies",
                        vendor=COLLUSION_VENDOR, invno=invno, template="T-77",
                        amount=round(rng.uniform(1800, 4600), 2),
                        desc="Field logistics support"))
                gt(code, quarter, "collusion", {"vendor": COLLUSION_VENDOR})
            quarter_rows[quarter] = rows
            subs_meta.append((quarter, qs, qe, submitted))

        # 2) budget lines derived from actual spend, with approval headroom —
        #    clean projects therefore cannot organically overrun a line
        cat_tot = {c: 0.0 for c in CATEGORIES}
        for rows in quarter_rows.values():
            for r in rows:
                if r["category"] in cat_tot:
                    cat_tot[r["category"]] += r["amount"]
        grand = sum(cat_tot.values())
        lines = {c: round(max(cat_tot[c] * rng.uniform(1.6, 2.8), grand * 0.02 + 500), -2)
                 for c in CATEGORIES}
        if overrun_ratio:
            lines["Travel"] = max(200.0, round(cat_tot["Travel"] / overrun_ratio, -1))
            for g in _gt:
                if g["project"] == code and g["type"] == "budget_overrun":
                    g["detail"].update(approved=lines["Travel"],
                                       spent=round(cat_tot["Travel"], 2))
        total = round(sum(lines.values()), -3)

        # 3) write documents
        subs = []
        for quarter, qs, qe, submitted in subs_meta:
            rows = quarter_rows[quarter]
            qdir = os.path.join(DOCS, code, quarter)
            os.makedirs(qdir, exist_ok=True)
            for n, r in enumerate(rows):
                if not r["make_pdf"]:
                    continue
                scanned = False
                if _scan_budget > 0 and not r["scanned"] and rng.random() < 0.004:
                    scanned, _scan_budget = True, _scan_budget - 1
                    gt(code, quarter, "scanned_receipt", {"invoice_number": r["invno"]})
                tpl = r["template"] or _vendor_template.get(r["vendor"], "T-01")
                write_invoice_pdf(os.path.join(qdir, f"inv_{r['invno']}_{n}.pdf"),
                                  r["vendor"], r["invno"], r["date"], r["pdf_amount"],
                                  r["desc"].replace(" (restated)", ""), name, tpl,
                                  bid_ref=r["bid_ref"], scanned=scanned)
            write_excel(os.path.join(qdir, "utilization.xlsx"), name, quarter, rows)
            subs.append({"quarter": quarter, "period_start": qs.isoformat(),
                         "period_end": qe.isoformat(), "submitted_at": submitted.isoformat(),
                         "dir": os.path.relpath(qdir, DATA_DIR)})
        projects.append({"code": code, "name": name, "sector": sector,
                         "program": "Development Grants 2024–26", "total_budget": total,
                         "start_date": start.isoformat(), "end_date": end.isoformat(),
                         "budget_lines": lines, "submissions": subs})

    with open(os.path.join(DATA_DIR, "projects.json"), "w") as f:
        json.dump(projects, f, indent=1)
    with open(os.path.join(DATA_DIR, "ground_truth.json"), "w") as f:
        json.dump(_gt, f, indent=1)
    print(f"generated {len(projects)} projects, {len(_gt)} ground-truth injections, "
          f"collusion trio: {collusion_trio}")


if __name__ == "__main__":
    generate()
