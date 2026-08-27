"""Audit findings letter — PDF export for a submission.

build_findings_pdf() is the single source of truth for the document and is
called by both the auditor workspace (/api/submissions/{sid}/report) and the
user portal (/api/portal/submissions/{sid}/report). A `layout` dict, coming
from a super-admin-defined report pattern, controls which sections appear, the
accent color, and whether structured evidence is shown.
"""
import datetime as dt
import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, HRFlowable
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db

router = APIRouter(prefix="/api")

SEV_COLOR = {"high": "#B3261E", "medium": "#B26A00", "low": "#5C6B66"}
DEFAULT_LAYOUT = {"sections": ["summary", "findings"], "accent": "#B26A00",
                  "show_evidence": True}


def build_findings_pdf(s: models.Submission, layout: dict = None):
    """Render the findings letter for submission `s` per `layout`, returning a
    StreamingResponse with the PDF."""
    layout = {**DEFAULT_LAYOUT, **(layout or {})}
    sections = layout.get("sections") or DEFAULT_LAYOUT["sections"]
    accent = layout.get("accent") or DEFAULT_LAYOUT["accent"]
    show_evidence = layout.get("show_evidence", True)
    p = s.project

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=0.9 * inch,
                            rightMargin=0.9 * inch, topMargin=0.8 * inch)
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=16, spaceAfter=2,
                        textColor=accent)
    small = ParagraphStyle("small", parent=ss["Normal"], fontSize=8.5, textColor="#5C6B66")
    body = ParagraphStyle("body", parent=ss["Normal"], fontSize=9.5, leading=13)
    fh = ParagraphStyle("fh", parent=ss["Heading4"], fontSize=10.5, spaceBefore=10, spaceAfter=2)
    ev = ParagraphStyle("ev", parent=ss["Normal"], fontSize=8.5, leading=11,
                        textColor="#5C6B66", leftIndent=10)

    el = [Paragraph("Project Funding Agency — Audit Findings Letter", h1),
          Paragraph("DRAFT · machine-assisted · requires human sign-off before issue", small),
          Spacer(1, 10),
          Paragraph(f"<b>Project:</b> {p.code} — {p.name}", body),
          Paragraph(f"<b>Reporting period:</b> {s.quarter} ({s.period_start} to {s.period_end}) "
                    f"· submitted {s.submitted_at}", body)]

    if "summary" in sections:
        el += [
            Paragraph(f"<b>Reported expenditure:</b> ${sum(e.amount or 0 for e in s.expenses):,.2f} "
                      f"across {len(s.expenses)} line items, {len(s.invoices)} supporting documents", body),
            Paragraph(f"<b>Risk assessment:</b> {s.risk_score:.0f}/100 ({s.risk_band.upper()})", body),
            Spacer(1, 6), HRFlowable(width="100%", color="#B8C4BF"), Spacer(1, 4)]

    if "findings" in sections:
        groups = [("confirmed", "Findings confirmed by the auditor"),
                  ("open", "Items pending review"),
                  ("dismissed", "Flags reviewed and dismissed")]
        any_flag = False
        for status, label in groups:
            flags = [f for f in s.flags if f.status == status]
            if not flags:
                continue
            any_flag = True
            el.append(Paragraph(label, ParagraphStyle("g", parent=ss["Heading3"], fontSize=12,
                                                       spaceBefore=12)))
            for i, f in enumerate(flags, 1):
                c = SEV_COLOR.get(f.severity, "#5C6B66")
                el.append(Paragraph(
                    f"{i}. <font color='{c}'><b>[{f.severity.upper()}]</b></font> {f.title}", fh))
                el.append(Paragraph(f.explanation, body))
                if f.review_note:
                    el.append(Paragraph(f"<b>Auditor note ({f.reviewed_by}):</b> {f.review_note}", body))
                if show_evidence and "evidence" in sections and f.evidence:
                    for k, v in (f.evidence or {}).items():
                        el.append(Paragraph(f"{k}: {v}", ev))
        if not any_flag:
            el.append(Paragraph("No findings were raised for this submission.", body))

    if "recommendations" in sections:
        el += [Spacer(1, 10), Paragraph("Recommendations",
               ParagraphStyle("g", parent=ss["Heading3"], fontSize=12)),
               Paragraph("Address confirmed findings before the next disbursement; retain "
                         "supporting documentation for all flagged line items.", body)]

    if "signoff" in sections:
        el += [Spacer(1, 16), Paragraph("Reviewed by: ____________________    Date: __________", body)]

    el += [Spacer(1, 16), HRFlowable(width="100%", color="#B8C4BF"), Spacer(1, 6),
           Paragraph(f"Generated {dt.datetime.utcnow():%Y-%m-%d %H:%M} UTC by the AI Financial "
                     "Audit Platform prototype. This letter is a draft prepared to assist a human "
                     "auditor; it is not an audit opinion.", small)]
    doc.build(el)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{p.code}_{s.quarter}_findings.pdf"'})


@router.get("/submissions/{sid}/report")
def findings_letter(sid: int, db: Session = Depends(get_db)):
    s = db.get(models.Submission, sid)
    if not s:
        raise HTTPException(404, "submission not found")
    return build_findings_pdf(s, DEFAULT_LAYOUT)
