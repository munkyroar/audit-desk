"""Invoice PDF extraction.

Strategy:
  1. pdfplumber for digital PDFs (text layer present).
  2. If no text layer (scanned receipt): rasterize with pypdfium2 and OCR with
     Tesseract. `ocr_used=True`, confidence reduced.
  3. Regex field parsing; `extraction_confidence` reflects how many core fields
     were recovered. Low-confidence extractions still enter the pipeline and are
     surfaced to the auditor rather than silently dropped.
"""
import datetime as dt
import hashlib
import re

import pdfplumber

FIELD_PATTERNS = {
    "vendor_name":    r"Vendor:\s*(.+)",
    "invoice_number": r"Invoice\s*(?:No|Number)[.:]?\s*([A-Z0-9\-\/]+)",
    "invoice_date":   r"Date:\s*([0-9]{4}-[0-9]{2}-[0-9]{2})",
    "description":    r"Description:\s*(.+)",
    "amount":         r"Amount\s*Due:\s*\$?\s*([0-9,]+\.?[0-9]*)",
    "bid_ref":        r"Bid\s*Ref:\s*([A-Z0-9\-]+)",
    "template_id":    r"Form\s*(T-[0-9]+)",
}
CORE = ["vendor_name", "invoice_number", "invoice_date", "amount"]


def _ocr_pdf(path):
    try:
        import pypdfium2 as pdfium
        import pytesseract
        pdf = pdfium.PdfDocument(path)
        text = []
        for page in pdf:
            bmp = page.render(scale=200 / 72)          # ~200 dpi
            text.append(pytesseract.image_to_string(bmp.to_pil()))
        return "\n".join(text)
    except Exception:
        return ""


def extract_invoice(path):
    with open(path, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()

    text, ocr_used = "", False
    try:
        with pdfplumber.open(path) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages).strip()
    except Exception:
        text = ""
    if len(text) < 20:                                  # scanned / no text layer
        text, ocr_used = _ocr_pdf(path), True

    out = {"file_path": path, "sha256": sha, "ocr_used": ocr_used,
           "vendor_name": None, "invoice_number": None, "invoice_date": None,
           "amount": None, "description": None, "bid_ref": None, "template_id": None}
    for field, pat in FIELD_PATTERNS.items():
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            out[field] = m.group(1).strip()

    if out["invoice_date"]:
        try:
            out["invoice_date"] = dt.date.fromisoformat(out["invoice_date"])
        except ValueError:
            out["invoice_date"] = None
    if out["amount"]:
        try:
            out["amount"] = float(str(out["amount"]).replace(",", ""))
        except ValueError:
            out["amount"] = None

    got = sum(1 for f in CORE if out[f] is not None)
    out["extraction_confidence"] = round((got / len(CORE)) * (0.85 if ocr_used else 1.0), 2)
    return out
