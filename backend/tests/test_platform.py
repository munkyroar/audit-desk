"""Tests: rule engine, anomaly detectors, risk scoring, API smoke.

Unit tests use lightweight fake objects (no DB); API tests run against the
seeded SQLite database.
"""
import datetime as dt
import math
import random
from types import SimpleNamespace as NS

import pytest

from app.engine import anomalies, risk, rules


def exp(**kw):
    d = dict(id=1, row_ref="Utilization!A6:F6", category="Supplies",
             description="test", vendor_name="V", invoice_ref="X-1",
             expense_date=dt.date(2025, 5, 1), amount=500.0, matched_invoice_id=None,
             submission=NS(period_start=dt.date(2025, 4, 1)), submission_id=1)
    d.update(kw); return NS(**d)


def inv(**kw):
    d = dict(id=1, vendor_name="V", invoice_number="X-1", invoice_date=dt.date(2025, 5, 1),
             amount=500.0, description="test", bid_ref=None, sha256=None,
             template_id="T-01", file_path="x.pdf", submission_id=1)
    d.update(kw); return NS(**d)


def make_sub(expenses=(), invoices=()):
    return NS(expenses=list(expenses), invoices=list(invoices), quarter="2025Q2",
              period_start=dt.date(2025, 4, 1), period_end=dt.date(2025, 6, 30),
              submitted_at=dt.date(2025, 7, 10))


PROJECT = NS(start_date=dt.date(2024, 9, 1), end_date=dt.date(2026, 9, 1))


def detectors(flags):
    return {f["detector"] for f in flags}


class TestRules:
    def test_r1_budget_overrun_cumulative(self):
        sub = make_sub(expenses=[exp(category="Travel", amount=6000)])
        prior = [exp(category="Travel", amount=6000)]
        lines = [NS(category="Travel", approved_amount=10000)]
        flags = rules.evaluate_submission(sub, PROJECT, prior, lines)
        assert "R1" in detectors(flags)
        # within tolerance → no flag
        flags2 = rules.evaluate_submission(make_sub(expenses=[exp(category="Travel", amount=4000)]),
                                           PROJECT, [], lines)
        assert "R1" not in detectors(flags2)

    def test_r2_ineligible(self):
        sub = make_sub(expenses=[exp(category="Entertainment")])
        assert "R2" in detectors(rules.evaluate_submission(sub, PROJECT, [], []))

    def test_r3_bid_threshold(self):
        sub = make_sub(invoices=[inv(amount=15000)])
        assert "R3" in detectors(rules.evaluate_submission(sub, PROJECT, [], []))
        sub_ok = make_sub(invoices=[inv(amount=15000, bid_ref="BID-1")])
        assert "R3" not in detectors(rules.evaluate_submission(sub_ok, PROJECT, [], []))

    def test_r5_outside_project_period(self):
        sub = make_sub(expenses=[exp(expense_date=dt.date(2024, 1, 5))])
        assert "R5" in detectors(rules.evaluate_submission(sub, PROJECT, [], []))

    def test_r7_missing_invoice(self):
        sub = make_sub(expenses=[exp(amount=2500, matched_invoice_id=None)])
        assert "R7" in detectors(rules.evaluate_submission(sub, PROJECT, [], []))

    def test_r9_duplicate_invoice_number(self):
        sub = make_sub(invoices=[inv(id=1), inv(id=2)])
        assert "R9" in detectors(rules.evaluate_submission(sub, PROJECT, [], []))


class TestAnomalies:
    def test_duplicate_sha(self):
        flags = anomalies.duplicate_invoices([inv(id=1, sha256="abc"), inv(id=2, sha256="abc")])
        assert flags and flags[0]["severity"] == "high"
        assert flags[0]["evidence"]["invoices"][0]["invoice_id"] == 1

    def test_benford_detects_fabricated_uniform(self):
        rng = random.Random(1)
        bad = [rng.uniform(4000, 9999) for _ in range(80)]
        flag, stats = anomalies.benford(bad)
        assert flag is not None and stats["chi2"] > 20

    def test_benford_passes_lognormal(self):
        rng = random.Random(2)
        good = [math.exp(rng.gauss(7, 1.2)) for _ in range(200)]
        flag, _ = anomalies.benford(good)
        assert flag is None

    def test_split_purchase(self):
        d = dt.date(2025, 5, 1)
        invs = [inv(id=k, amount=4000, invoice_number=f"S-{k}",
                    invoice_date=d + dt.timedelta(days=k)) for k in range(3)]
        flags = anomalies.split_or_shave(invs)
        assert any(f["severity"] == "high" for f in flags)

    def test_shave(self):
        flags = anomalies.split_or_shave([inv(amount=9800)])
        assert any("under" in f["title"] for f in flags)

    def test_no_split_for_spaced_purchases(self):
        d = dt.date(2025, 4, 1)
        invs = [inv(id=k, amount=6000, invoice_number=f"S-{k}",
                    invoice_date=d + dt.timedelta(days=20 * k)) for k in range(3)]
        assert not any(f["severity"] == "high" for f in anomalies.split_or_shave(invs))

    def test_collusion_sequential_across_projects(self):
        pjs = [NS(id=k, code=f"PRJ-{k}") for k in range(3)]
        rows = [(inv(id=k, invoice_number=f"MFS-{1000+k}", template_id="T-77",
                     submission_id=k), pjs[k % 3]) for k in range(6)]
        alerts = anomalies.vendor_collusion(rows)
        assert alerts and alerts[0]["severity"] == "high"
        assert len(alerts[0]["evidence"]["graph"]["nodes"]) == 4


class TestRisk:
    def test_score_and_band(self):
        flags = [{"source": "rule", "severity": "high", "detector": "R1", "title": "t"},
                 {"source": "anomaly", "severity": "high", "detector": "a", "title": "t"}]
        score, band, br = risk.score_submission(flags)
        assert score == 40 and band == "medium"
        assert br["rule_component"] == 22 and br["anomaly_component"] == 18

    def test_dismissed_excluded(self):
        flags = [{"source": "rule", "severity": "high", "detector": "R1",
                  "title": "t", "status": "dismissed"}]
        score, band, _ = risk.score_submission(flags)
        assert score == 0 and band == "low"


class TestAPI:
    @pytest.fixture(scope="class")
    def client(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.auth import hash_password
        from app.database import SessionLocal
        from app import models

        db = SessionLocal()
        if not db.query(models.User).filter_by(username="_test").first():
            db.add(models.User(username="_test", hashed_password=hash_password("_test_pw"),
                               display_name="Test Auditor"))
            db.commit()
        db.close()

        c = TestClient(app)
        r = c.post("/api/auth/login", json={"username": "_test", "password": "_test_pw"})
        assert r.status_code == 200, "test login failed -- auth is broken"
        return c

    def test_queue_sorted_by_risk(self, client):
        rows = client.get("/api/submissions").json()
        scores = [r["risk_score"] for r in rows]
        assert scores == sorted(scores, reverse=True) and len(rows) == 100

    def test_workflow_a_case_present(self, client):
        rows = client.get("/api/submissions?q=PRJ-0142").json()
        q2 = next(r for r in rows if r["quarter"] == "2025Q2")
        assert q2["risk_band"] == "high"
        detail = client.get(f"/api/submissions/{q2['id']}").json()
        assert any(f["detector"] == "R1" for f in detail["flags"])
        assert any(f["detector"] == "duplicate_invoices" for f in detail["flags"])

    def test_review_roundtrip(self, client):
        rows = client.get("/api/submissions?q=PRJ-0142").json()
        sid = next(r for r in rows if r["quarter"] == "2025Q2")["id"]
        fid = client.get(f"/api/submissions/{sid}").json()["flags"][0]["id"]
        r = client.post(f"/api/flags/{fid}/review",
                        json={"action": "confirm", "note": "verified"}).json()
        assert r["status"] == "confirmed"
        r2 = client.post(f"/api/flags/{fid}/review", json={"action": "reopen"}).json()
        assert r2["status"] == "open"

    def test_findings_report_pdf(self, client):
        sid = client.get("/api/submissions").json()[0]["id"]
        r = client.get(f"/api/submissions/{sid}/report")
        assert r.status_code == 200 and r.content[:4] == b"%PDF"

    def test_disbursement_check(self, client):
        pid = client.get("/api/projects").json()[0]["id"]
        r = client.post(f"/api/projects/{pid}/disbursement-check").json()
        assert r["recommendation"] in {"green", "amber", "red"} and r["reasons"]

    def test_nl_query_workflow_d(self, client):
        r = client.post("/api/query", json={
            "q": "Show me all projects where consultant fees grew more than 50% quarter-over-quarter"}).json()
        assert r["engine"] == "parser" and r["query_ir"]["intent"] == "category_growth"

    def test_portfolio_alert(self, client):
        alerts = client.get("/api/portfolio/alerts").json()
        assert any(a["detector"] == "vendor_collusion" for a in alerts)
