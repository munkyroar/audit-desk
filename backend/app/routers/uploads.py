"""Real document intake.

A grantee (or auditor, for now) submits an Excel utilization report plus
supporting invoice PDFs. This runs them through the EXACT SAME extraction and
audit pipeline the synthetic dataset uses -- excel_parser, pdf_parser,
normalize, audit_submission all get called unchanged. Uploading isn't a
different code path from generation; it's a different way of getting a file
onto disk before that same pipeline runs.
"""
import datetime as dt
import os
import re
import shutil

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db, DATA_ROOT
from ..engine.audit import audit_submission
from ..engine.rules import load_catalog
from ..extraction.excel_parser import parse_utilization_report
from ..extraction.normalize import match_invoices
from ..extraction.pdf_parser import extract_invoice
from ..serialize import submission_detail
from ..validators import assert_looks_like_pdf, assert_looks_like_xlsx

router = APIRouter(prefix="/api")

UPLOAD_ROOT = os.path.join(DATA_ROOT, "uploads")
MAX_BYTES = 15 * 1024 * 1024          # 15MB per file -- real uploads need a cap
SAFE = re.compile(r"[^A-Za-z0-9_.\-]")


def _safe_name(name):
    return SAFE.sub("_", os.path.basename(name or "file"))[:120]


async def _save(upload: UploadFile, dest_dir: str, prefix: str, kind: str = None) -> str:
    data = await upload.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"{upload.filename} exceeds the 15MB upload limit")
    if kind == "xlsx":
        assert_looks_like_xlsx(data, upload.filename)
    elif kind == "pdf":
        assert_looks_like_pdf(data, upload.filename)
    path = os.path.join(dest_dir, f"{prefix}_{_safe_name(upload.filename)}")
    with open(path, "wb") as f:
        f.write(data)
    return path


@router.post("/submissions/upload")
async def upload_submission(
    project_id: int = Form(...),
    quarter: str = Form(...),
    period_start: str = Form(...),
    period_end: str = Form(...),
    submitted_at: str = Form(...),
    utilization_report: UploadFile = File(...),
    invoices: list[UploadFile] = File(default_factory=list),
    db: Session = Depends(get_db),
):
    project = db.get(models.Project, project_id)
    if not project:
        raise HTTPException(404, "project not found")
    if not utilization_report.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(422, "utilization report must be a .xlsx file")

    qdir = os.path.join(UPLOAD_ROOT, project.code, quarter)
    os.makedirs(qdir, exist_ok=True)

    xls_path = await _save(utilization_report, qdir, "utilization", kind="xlsx")
    try:
        _, rows = parse_utilization_report(xls_path)
    except Exception as e:
        raise HTTPException(422, f"couldn't read the utilization report: {e}")
    if not rows:
        raise HTTPException(422, "no expense rows found -- check the report matches the expected layout")

    sub = models.Submission(
        project_id=project.id, quarter=quarter,
        period_start=dt.date.fromisoformat(period_start),
        period_end=dt.date.fromisoformat(period_end),
        submitted_at=dt.date.fromisoformat(submitted_at),
        excel_path=os.path.relpath(xls_path, DATA_ROOT), status="pending")
    db.add(sub); db.flush()

    for r in rows:
        db.add(models.ReportedExpense(submission_id=sub.id, **r))

    for i, up in enumerate(invoices):
        if not up.filename.lower().endswith(".pdf"):
            continue
        inv_path = await _save(up, qdir, f"inv{i}", kind="pdf")
        try:
            data = extract_invoice(inv_path)
        except Exception:
            continue                    # one bad PDF shouldn't sink the whole submission
        data["file_path"] = os.path.relpath(data["file_path"], DATA_ROOT)
        db.add(models.Invoice(submission_id=sub.id, **data))
    db.flush()

    match_invoices(list(sub.expenses), list(sub.invoices))
    db.commit()

    audit_submission(db, sub, load_catalog())
    db.commit()

    return submission_detail(sub)
