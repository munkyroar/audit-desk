"""Serialization helpers (ORM → JSON-safe dicts)."""


def flag_out(f):
    return {"id": f.id, "project_id": f.project_id, "submission_id": f.submission_id,
            "source": f.source, "detector": f.detector, "severity": f.severity,
            "title": f.title, "explanation": f.explanation, "evidence": f.evidence or {},
            "status": f.status, "review_note": f.review_note, "reviewed_by": f.reviewed_by,
            "reviewed_at": str(f.reviewed_at) if f.reviewed_at else None,
            "created_at": f.created_at.isoformat() if f.created_at else None}


def expense_out(e):
    return {"id": e.id, "row_ref": e.row_ref, "category": e.category,
            "description": e.description, "vendor_name": e.vendor_name,
            "invoice_ref": e.invoice_ref, "expense_date": str(e.expense_date),
            "amount": e.amount, "matched_invoice_id": e.matched_invoice_id}


def invoice_out(i):
    return {"id": i.id, "vendor_name": i.vendor_name, "invoice_number": i.invoice_number,
            "invoice_date": str(i.invoice_date), "amount": i.amount,
            "description": i.description, "bid_ref": i.bid_ref,
            "extraction_confidence": i.extraction_confidence, "ocr_used": i.ocr_used}


def submission_row(s):
    open_flags = [f for f in s.flags if f.status == "open"]
    return {"id": s.id, "project_code": s.project.code, "project_name": s.project.name,
            "sector": s.project.sector, "quarter": s.quarter,
            "submitted_at": str(s.submitted_at), "status": s.status,
            "risk_score": s.risk_score, "risk_band": s.risk_band,
            "open_flags": len(open_flags),
            "high_flags": sum(1 for f in open_flags if f.severity == "high"),
            "total_reported": round(sum(e.amount or 0 for e in s.expenses), 2),
            "n_invoices": len(s.invoices)}


def submission_detail(s):
    d = submission_row(s)
    p = s.project
    d.update({
        "period_start": str(s.period_start), "period_end": str(s.period_end),
        "risk_breakdown": s.risk_breakdown or {},
        "project": {"id": p.id, "code": p.code, "name": p.name, "sector": p.sector,
                    "program": p.program, "total_budget": p.total_budget,
                    "start_date": str(p.start_date), "end_date": str(p.end_date),
                    "budget_lines": {b.category: b.approved_amount for b in p.budget_lines}},
        "flags": [flag_out(f) for f in sorted(
            s.flags, key=lambda f: ({"high": 0, "medium": 1, "low": 2}[f.severity], f.id))],
        "expenses": [expense_out(e) for e in s.expenses],
        "invoices": [invoice_out(i) for i in s.invoices],
    })
    return d
