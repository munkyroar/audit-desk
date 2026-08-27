"""Workflow D — natural-language audit query (stretch goal).

Two translation engines produce the same intermediate representation (QueryIR),
executed by shared, fully grounded executors over the database:

  1. Deterministic regex parser (always available, no external calls).
  2. Optional LLM translation via the Anthropic API — used only when
     ANTHROPIC_API_KEY is set. The LLM only translates the question into
     QueryIR; it never generates figures. Results always come from SQL, and
     LLM-translated responses are labeled as such in the UI.

QueryIR: {"intent": ..., "params": {...}}
Intents: category_growth | risk_above | vendor_invoices | expenses_over | flags_filter
"""
import json
import os
import re
from collections import defaultdict

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..serialize import flag_out, invoice_out

router = APIRouter(prefix="/api")

CATEGORY_SYNONYMS = {
    "consultant": "Consultants", "consultants": "Consultants", "consultant fees": "Consultants",
    "consultancy": "Consultants", "travel": "Travel", "equipment": "Equipment",
    "supplies": "Supplies", "personnel": "Personnel", "salary": "Personnel",
    "training": "Training", "construction": "Construction", "admin": "Admin",
    "overhead": "Admin",
}


# ── executors (grounded: every number comes from the database) ────────────────
def exec_category_growth(db, params):
    cat = params.get("category", "Consultants")
    min_growth = float(params.get("min_growth_pct", 50))
    per = defaultdict(lambda: defaultdict(float))
    subs = db.query(models.Submission).all()
    sub_by_pq = {}
    for s in subs:
        for e in s.expenses:
            if e.category == cat and e.amount:
                per[s.project.code][s.quarter] += e.amount
        sub_by_pq[(s.project.code, s.quarter)] = s.id
    rows = []
    # Compare each project's own consecutive REPORTED quarters, not adjacent
    # entries in a portfolio-wide sorted quarter list -- the old version
    # compared quarter N to N+1 in that global list, which silently skips
    # real growth whenever a project's reporting cadence doesn't line up with
    # every other project's (a gap quarter, a later start date, etc.), making
    # this query miss matches that were genuinely there.
    for code, qs in per.items():
        proj_quarters = sorted(qs.keys())
        for a, b in zip(proj_quarters, proj_quarters[1:]):
            va, vb = qs[a], qs[b]
            if va > 0 and vb > va * (1 + min_growth / 100):
                rows.append({"project_code": code, "category": cat,
                             "quarter_from": a, "quarter_to": b,
                             "from_amount": round(va, 2), "to_amount": round(vb, 2),
                             "growth_pct": round((vb / va - 1) * 100, 1),
                             "submission_id": sub_by_pq.get((code, b))})
    rows.sort(key=lambda r: -r["growth_pct"])
    return {"columns": ["project_code", "category", "quarter_from", "quarter_to",
                        "from_amount", "to_amount", "growth_pct"], "rows": rows,
            "answer": f"{len(rows)} project(s) where {cat} grew more than "
                      f"{min_growth:.0f}% quarter-over-quarter."}


def exec_risk_above(db, params):
    th = float(params.get("min_score", 50))
    subs = [s for s in db.query(models.Submission).all() if s.risk_score >= th]
    subs.sort(key=lambda s: -s.risk_score)
    rows = [{"project_code": s.project.code, "project_name": s.project.name,
             "quarter": s.quarter, "risk_score": s.risk_score, "band": s.risk_band,
             "submission_id": s.id} for s in subs]
    return {"columns": ["project_code", "project_name", "quarter", "risk_score", "band"],
            "rows": rows, "answer": f"{len(rows)} submission(s) with risk score ≥ {th:.0f}."}


def exec_vendor_invoices(db, params):
    v = (params.get("vendor") or "").lower()
    inv = [(i, s) for s in db.query(models.Submission).all() for i in s.invoices
           if v and v in (i.vendor_name or "").lower()]
    rows = [dict(invoice_out(i), project_code=s.project.code, quarter=s.quarter,
                 submission_id=s.id) for i, s in inv]
    return {"columns": ["project_code", "quarter", "invoice_number", "vendor_name",
                        "invoice_date", "amount"], "rows": rows,
            "answer": f"{len(rows)} invoice(s) matching vendor '{params.get('vendor')}'."}


def exec_expenses_over(db, params):
    mn = float(params.get("min_amount", 5000))
    cat = params.get("category")
    out = []
    for s in db.query(models.Submission).all():
        for e in s.expenses:
            if e.amount and e.amount >= mn and (not cat or e.category == cat):
                out.append({"project_code": s.project.code, "quarter": s.quarter,
                            "category": e.category, "description": e.description,
                            "vendor_name": e.vendor_name, "amount": e.amount,
                            "expense_date": str(e.expense_date), "submission_id": s.id})
    out.sort(key=lambda r: -r["amount"])
    return {"columns": ["project_code", "quarter", "category", "description",
                        "vendor_name", "amount", "expense_date"], "rows": out[:100],
            "answer": f"{len(out)} expense(s) ≥ ${mn:,.0f}"
                      + (f" in {cat}." if cat else " across all categories.")}


def exec_flags_filter(db, params):
    qs = db.query(models.Flag)
    if params.get("severity"):
        qs = qs.filter(models.Flag.severity == params["severity"])
    if params.get("status"):
        qs = qs.filter(models.Flag.status == params["status"])
    flags = qs.all()
    det = params.get("detector_contains")
    if det:
        flags = [f for f in flags if det in f.detector or det in f.title.lower()]
    rows = []
    for f in flags[:100]:
        r = flag_out(f)
        if f.submission_id:
            s = db.get(models.Submission, f.submission_id)
            r.update(project_code=s.project.code, quarter=s.quarter)
        rows.append(r)
    return {"columns": ["project_code", "quarter", "detector", "severity", "title", "status"],
            "rows": rows, "answer": f"{len(flags)} flag(s) match."}


EXECUTORS = {"category_growth": exec_category_growth, "risk_above": exec_risk_above,
             "vendor_invoices": exec_vendor_invoices, "expenses_over": exec_expenses_over,
             "flags_filter": exec_flags_filter}


# ── engine 1: deterministic parser ────────────────────────────────────────────
def parse_query(q):
    ql = q.lower()
    m = re.search(r"(consultant\w*|travel|equipment|supplies|personnel|training|"
                  r"construction|admin|overhead)[\w ]*?(?:grew|grow|increase\w*|rose)"
                  r"[^0-9]*([0-9]+)\s*%", ql)
    if m:
        return {"intent": "category_growth",
                "params": {"category": CATEGORY_SYNONYMS.get(m.group(1).rstrip("s") if m.group(1).endswith("ss") else m.group(1), m.group(1).title()),
                           "min_growth_pct": float(m.group(2))}}
    m = re.search(r"risk[^0-9]*(?:above|over|>=?|at least)\s*([0-9]+)", ql)
    if m:
        return {"intent": "risk_above", "params": {"min_score": float(m.group(1))}}
    m = re.search(r"invoices?\s+(?:from|by)\s+([a-z0-9 &.\-']+)", ql)
    if m:
        return {"intent": "vendor_invoices", "params": {"vendor": m.group(1).strip(" ?.")}}
    m = re.search(r"expenses?[^0-9$]*(?:over|above|>=?)\s*\$?\s*([0-9,]+)", ql)
    if m:
        params = {"min_amount": float(m.group(1).replace(",", ""))}
        for syn, cat in CATEGORY_SYNONYMS.items():
            if syn in ql:
                params["category"] = cat
                break
        return {"intent": "expenses_over", "params": params}
    if "flag" in ql:
        params = {}
        for sev in ("high", "medium", "low"):
            if sev in ql:
                params["severity"] = sev
        for st in ("open", "confirmed", "dismissed"):
            if st in ql:
                params["status"] = st
        if "duplicate" in ql:
            params["detector_contains"] = "duplicate"
        return {"intent": "flags_filter", "params": params}
    return None


# ── engine 2: optional LLM translation (grounded execution) ───────────────────
LLM_SYSTEM = """Translate the auditor's question into exactly one JSON object, no prose:
{"intent": <one of category_growth|risk_above|vendor_invoices|expenses_over|flags_filter>,
 "params": {...}}
params by intent:
 category_growth: category (one of Personnel,Equipment,Travel,Supplies,Consultants,Training,Construction,Admin), min_growth_pct
 risk_above: min_score
 vendor_invoices: vendor
 expenses_over: min_amount, optional category
 flags_filter: optional severity(high|medium|low), status(open|confirmed|dismissed), detector_contains
If the question fits no intent, output {"intent": null}."""


def llm_translate(q):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None, None
    try:
        r = httpx.post("https://api.anthropic.com/v1/messages",
                       headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                       json={"model": "claude-sonnet-4-6", "max_tokens": 300,
                             "system": LLM_SYSTEM,
                             "messages": [{"role": "user", "content": q}]},
                       timeout=20)
        r.raise_for_status()
        txt = "".join(b.get("text", "") for b in r.json().get("content", []))
        ir = json.loads(re.sub(r"```json|```", "", txt).strip())
        return (ir if ir.get("intent") in EXECUTORS else None), "llm"
    except Exception:
        return None, None


class Query(BaseModel):
    q: str


@router.post("/query")
def nl_query(body: Query, db: Session = Depends(get_db)):
    ir = parse_query(body.q)
    engine = "parser" if ir else None
    if not ir:
        ir, engine = llm_translate(body.q)
    if not ir:
        return {"engine": None, "answer": "I couldn't map that question to a supported query. "
                "Try e.g. \"Show me all projects where consultant fees grew more than 50% "
                "quarter-over-quarter\", \"submissions with risk above 60\", "
                "\"invoices from Meridian Field Services\", or \"expenses over $8,000 in Equipment\".",
                "rows": [], "columns": [], "query_ir": None,
                "llm_available": bool(os.environ.get("ANTHROPIC_API_KEY"))}
    result = EXECUTORS[ir["intent"]](db, ir.get("params", {}))
    return {"engine": engine, "query_ir": ir, "llm_available":
            bool(os.environ.get("ANTHROPIC_API_KEY")),
            "disclaimer": ("Query translated by an LLM; all figures are computed directly "
                           "from extracted data." if engine == "llm" else None), **result}
