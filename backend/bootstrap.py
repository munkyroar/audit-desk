"""One-time setup: create the first super-admin and seed default forms + report
patterns. Safe to re-run -- it only fills in what's missing.

Usage:
    python bootstrap.py <super_admin_username> <password> [email]
"""
import sys

from app.database import Base, SessionLocal, engine
from app import models
from app.auth import hash_password

Base.metadata.create_all(engine)


def seed_sample_projects(db):
    """Create a few fully-populated sample projects (owned by the demo applicant)
    so the workspace looks alive on first open: objectives + KPIs, a usage bar,
    some disbursements, and matching timeline events. Idempotent by project code."""
    import datetime as dt

    owner = db.query(models.User).filter_by(username="applicant_demo").first()
    if owner is None:
        return  # demo users weren't seeded

    def ev(project_id, kind, summary, actor="system", role="system"):
        db.add(models.TimelineEvent(project_id=project_id, kind=kind, actor=actor,
                                    actor_role=role, summary=summary))

    today = dt.date.today()
    samples = [
        dict(code="PRJ-1001", name="Clean Water Wells — Northern Districts",
             sector="WASH", program="Rural Infrastructure", budget=120000.0,
             start=today - dt.timedelta(days=120), end=today + dt.timedelta(days=245),
             disbursed=[(48000, "Mobilization"), (24000, "Phase 1")],
             objectives=[
                 ("Provide clean water access to 10 villages",
                  [("Wells constructed", "water wells", "wells", 10, 4, 80000,
                    today + dt.timedelta(days=180)),
                   ("Households connected", "household taps", "households", 500, 180, 30000,
                    today + dt.timedelta(days=200))]),
             ],
             flags=[
                 ("performance", "schedule_lag", "medium",
                  "Well construction slightly behind schedule",
                  "40% of the timeline elapsed but only 40% of wells complete; margin is thin.",
                  "open"),
             ]),
        dict(code="PRJ-1002", name="Rural School Construction — Phase II",
             sector="Education", program="Community Development", budget=300000.0,
             start=today - dt.timedelta(days=60), end=today + dt.timedelta(days=305),
             disbursed=[(90000, "Foundation & materials")],
             objectives=[
                 ("Build and equip 3 primary schools",
                  [("Schools built", "school buildings", "schools", 3, 1, 240000,
                    today + dt.timedelta(days=270)),
                   ("Classrooms furnished", "furnished classrooms", "classrooms", 18, 6, 45000,
                    today + dt.timedelta(days=290))]),
             ],
             flags=[
                 ("rule", "R7_duplicate_invoice", "high",
                  "Possible duplicate invoice detected",
                  "Two invoices from the same vendor share an identical amount and date.",
                  "escalated"),
                 ("anomaly", "vendor_concentration", "medium",
                  "High vendor concentration",
                  "78% of spend so far routed to a single supplier — review for competitive bidding.",
                  "open"),
             ]),
        dict(code="PRJ-1003", name="Vocational Training Centre — Skills for Youth",
             sector="Livelihoods", program="Youth Empowerment", budget=85000.0,
             start=today - dt.timedelta(days=200), end=today + dt.timedelta(days=30),
             disbursed=[(30000, "Setup"), (25000, "Trainers"), (15000, "Equipment")],
             objectives=[
                 ("Train 200 youth in market-ready skills",
                  [("Youth trained", "trainees certified", "trainees", 200, 150, 60000,
                    today + dt.timedelta(days=20))]),
                 ("Establish an equipped training facility",
                  [("Workshops equipped", "equipped workshops", "workshops", 4, 4, 20000,
                    today - dt.timedelta(days=10))]),
             ],
             flags=[
                 ("kpi", "budget_overrun", "high",
                  "Training budget nearly exhausted",
                  "82% of the total budget released with 25% of the timeline remaining.",
                  "open"),
                 ("board", "board_raised", "low",
                  "Board note: confirm certification body accreditation",
                  "Please attach the accreditation certificate for the training partner.",
                  "escalated"),
             ]),
    ]

    created = 0
    for s in samples:
        if db.query(models.Project).filter_by(code=s["code"]).first():
            continue
        p = models.Project(code=s["code"], name=s["name"], sector=s["sector"],
                           program=s["program"], total_budget=s["budget"],
                           start_date=s["start"], end_date=s["end"], status="active",
                           owner_user_id=owner.id)
        db.add(p); db.flush()
        db.add(models.UsageBar(project_id=p.id, threshold_pct=80.0))
        ev(p.id, "project.created", f"Project {s['code']} created (sample data)")

        for amount, note in s["disbursed"]:
            db.add(models.Disbursement(project_id=p.id, amount=amount, note=note,
                                       released_by="finance_lead"))
            ev(p.id, "disbursement.released", f"Released {amount:,.0f} — {note}",
               actor="finance_lead", role="finance")

        for title, kpis in s["objectives"]:
            obj = models.Objective(project_id=p.id, title=title, defined_by="evaluation_lead",
                                  defined_role="evaluation", status="in_progress")
            db.add(obj); db.flush()
            ev(p.id, "objective.added", f"Objective added: {title}",
               actor="evaluation_lead", role="evaluation")
            for name, tangible, unit, target, current, ceiling, due in kpis:
                status = "met" if current >= target else "on_track"
                db.add(models.KPI(objective_id=obj.id, project_id=p.id, name=name,
                                 tangible_output=tangible, unit=unit, target_value=target,
                                 current_value=current, budget_ceiling=ceiling, due_date=due,
                                 defined_by="evaluation_lead", defined_role="evaluation",
                                 status=status))

        for source, detector, severity, title, explanation, fstatus in s.get("flags", []):
            raiser = "board_head" if source == "board" else "system"
            db.add(models.Flag(project_id=p.id, source=source, detector=detector,
                              severity=severity, title=title, explanation=explanation,
                              status=fstatus, raised_by=raiser,
                              escalated_by="monitoring_lead" if fstatus == "escalated" and source != "board" else None))
            ev(p.id, "flag.raised", f"Flag raised: {title}",
               actor=raiser, role="board" if source == "board" else "monitoring")
        created += 1

    if created:
        db.commit()
        print(f"seeded {created} sample project(s) owned by applicant_demo")


def seed_bulk_projects(db, count=20):
    """Procedurally generate `count` varied projects so every workspace tab has
    real data: objectives with timelines (some overdue → auto-flagged), phases
    with categories, parsed-style spending records, disbursements, KPIs, and a
    mix of open/escalated flags. Idempotent by project code (PRJ-2001..)."""
    import datetime as dt
    import random

    rng = random.Random(42)  # deterministic so reseeds are stable
    owner = db.query(models.User).filter_by(username="applicant_demo").first()
    if owner is None:
        return

    # Create a few extra applicant accounts so projects are spread across
    # different owners (each applicant sees only their own on the portal).
    from app.auth import hash_password
    extra_applicants = [
        ("applicant_khan", "Khan Enterprises"),
        ("applicant_meridian", "Meridian NGO"),
        ("applicant_summit", "Summit Foundation"),
    ]
    owners = [owner]
    for uname, disp in extra_applicants:
        u = db.query(models.User).filter_by(username=uname).first()
        if u is None:
            u = models.User(username=uname, email=f"{uname}@agency.local",
                            hashed_password=hash_password("Demo1234!"),
                            display_name=disp, role=models.ROLE_USER, is_active=True,
                            must_change_password=False)
            db.add(u); db.flush()
            print(f"seeded demo applicant: {uname} / Demo1234!")
        owners.append(u)

    sectors = ["WASH", "Education", "Health", "Livelihoods", "Energy", "Agriculture",
               "Infrastructure", "Governance", "Environment", "ICT"]
    programs = ["Rural Development", "Community Resilience", "Youth Empowerment",
                "Climate Adaptation", "Digital Access", "Food Security"]
    name_a = ["Clean Water", "Solar Microgrid", "Primary Health", "Vocational Skills",
              "School Rebuild", "Irrigation Canal", "Women's Cooperative", "Road Access",
              "Mobile Clinic", "Seed Bank", "E-Governance", "Flood Defense",
              "Reforestation", "Fisheries", "Broadband Rollout", "Sanitation",
              "Livestock Vaccination", "Teacher Training", "Waste Recycling", "Grain Storage"]
    name_b = ["Northern Districts", "Coastal Belt", "Highland Region", "Riverine Zone",
              "Peri-Urban Wards", "Eastern Corridor", "Valley Cluster", "Border Union Councils"]
    categories = ["HR", "Tech", "Hardware", "Logistics", "Training", "Materials"]
    vendors = ["Acme Supplies", "TechnoSystems", "BuildRight Co", "GreenFields Ltd",
               "Nova Logistics", "PrimeVendor", "UnitedWorks", "Skyline Traders"]

    flag_bank = [
        ("performance", "schedule_lag", "medium", "Delivery behind schedule",
         "Timeline elapsed outpaces measured progress; margin is thin.", "open"),
        ("rule", "R7_duplicate_invoice", "high", "Possible duplicate invoice",
         "Two invoices from one vendor share an identical amount and date.", "escalated"),
        ("anomaly", "vendor_concentration", "medium", "High vendor concentration",
         "A large share of spend routed to a single supplier — review bidding.", "open"),
        ("kpi", "budget_overrun", "high", "Budget nearly exhausted",
         "Most of the budget released with significant timeline remaining.", "open"),
        ("board", "board_raised", "low", "Board note: confirm documentation",
         "Please attach the supporting accreditation/registration certificate.", "escalated"),
        ("anomaly", "round_number_bias", "low", "Round-number spending pattern",
         "An unusual number of expenses are exact round figures.", "open"),
    ]

    def ev(pid, kind, summary, actor="system", role="system", when=None):
        e = models.TimelineEvent(project_id=pid, kind=kind, actor=actor,
                                 actor_role=role, summary=summary)
        if when:
            e.created_at = when
        db.add(e)

    today = dt.date.today()
    created = 0
    for i in range(count):
        code = f"PRJ-2{i+1:03d}"
        if db.query(models.Project).filter_by(code=code).first():
            continue
        budget = rng.choice([60, 85, 120, 150, 200, 300, 450]) * 1000.0
        age = rng.randint(30, 260)
        length = rng.randint(180, 480)
        start = today - dt.timedelta(days=age)
        end = start + dt.timedelta(days=length)
        status = rng.choices(["active", "active", "active", "completing", "closed"],
                             weights=[5, 5, 5, 2, 1])[0]
        nm = f"{name_a[i % len(name_a)]} — {rng.choice(name_b)}"
        proj_owner = owners[i % len(owners)]  # round-robin across applicants
        p = models.Project(code=code, name=nm, sector=rng.choice(sectors),
                           program=rng.choice(programs), total_budget=budget,
                           start_date=start, end_date=end, status=status,
                           owner_user_id=proj_owner.id)
        db.add(p); db.flush()
        db.add(models.UsageBar(project_id=p.id, threshold_pct=rng.choice([70.0, 75.0, 80.0, 85.0])))
        ev(p.id, "project.created", f"Project {code} created (sample data)",
           when=dt.datetime.combine(start, dt.time(9)))

        # disbursements
        released_total = 0.0
        for j in range(rng.randint(1, 3)):
            amt = round(budget * rng.uniform(0.15, 0.35), -2)
            released_total += amt
            db.add(models.Disbursement(project_id=p.id, amount=amt,
                                       note=f"Tranche {j+1}", released_by="finance_lead"))
            ev(p.id, "disbursement.released", f"Released {amt:,.0f} — Tranche {j+1}",
               actor="finance_lead", role="finance")

        # phases + categories + spending
        n_phases = rng.randint(1, 3)
        phase_objs = []
        planned_per_phase = budget / n_phases
        for ph_i in range(n_phases):
            ph = models.Phase(project_id=p.id, name=f"Phase {ph_i+1}", ordinal=ph_i+1,
                              planned_amount=round(planned_per_phase, -2),
                              defined_by=proj_owner.username)
            db.add(ph); db.flush()
            phase_objs.append(ph)
            cats = rng.sample(categories, rng.randint(2, 4))
            per_cat = planned_per_phase / len(cats)
            for cn in cats:
                cat = models.PhaseCategory(phase_id=ph.id, project_id=p.id, name=cn,
                                           planned_amount=round(per_cat, -2))
                db.add(cat); db.flush()
                # a few spending rows per category (up to what's been released)
                for _ in range(rng.randint(0, 3)):
                    spend = round(per_cat * rng.uniform(0.1, 0.5), -2)
                    if spend <= 0:
                        continue
                    d = start + dt.timedelta(days=rng.randint(1, max(1, age)))
                    db.add(models.SpendingRecord(
                        project_id=p.id, phase_id=ph.id, category_id=cat.id,
                        phase_name=ph.name, category_name=cn,
                        description=f"{cn} expense", vendor=rng.choice(vendors),
                        amount=spend, spent_on=d, row_ref=f"Spending!{rng.randint(2,40)}",
                        source_file="sample", uploaded_by=proj_owner.username))
        ev(p.id, "spending.uploaded", "Spending sheet ingested (sample data)",
           actor=proj_owner.username, role="user")

        # objectives with timelines — some overdue to trigger auto-flags
        n_obj = rng.randint(2, 4)
        for o_i in range(n_obj):
            # ~40% overdue, ~30% complete, rest in progress
            roll = rng.random()
            if roll < 0.4:
                due = today - dt.timedelta(days=rng.randint(5, 90))
                prog = rng.choice([0, 20, 35, 50, 60])
                ostatus = "in_progress"
            elif roll < 0.7:
                due = today + dt.timedelta(days=rng.randint(20, 200))
                prog = 100
                ostatus = "complete"
            else:
                due = today + dt.timedelta(days=rng.randint(10, 200))
                prog = rng.choice([10, 25, 40, 55, 70])
                ostatus = "in_progress"
            scope = rng.choice(["proposal", "project"])
            drole = "user" if scope == "proposal" else "evaluation"
            obj = models.Objective(
                project_id=p.id, title=f"Objective {o_i+1}: {rng.choice(['deliver','build','train','equip','establish'])} milestone",
                description="Sample objective with a tracked timeline.",
                defined_by=proj_owner.username if scope == "proposal" else "evaluation_lead",
                defined_role=drole, scope=scope, due_date=due, progress_pct=float(prog),
                status=ostatus,
                completed_at=dt.datetime.utcnow() if ostatus == "complete" else None)
            db.add(obj); db.flush()
            # progress notes -> history for the detail view
            steps = [s for s in (25, 50, 75, prog) if s <= prog]
            for st in sorted(set(steps)):
                db.add(models.ObjectiveProgress(objective_id=obj.id, progress_pct=float(st),
                                                note=f"Reached {st}%", reported_by=proj_owner.username,
                                                reported_role="user"))
            # apply the same timeline flag logic the engine uses
            if ostatus != "complete" and due < today:
                overdue = (today - due).days
                obj.flagged = True
                obj.flag_reason = (f"Overdue by {overdue} day{'s' if overdue != 1 else ''}; "
                                   f"{prog:.0f}% complete (due {due}).")
                obj.flagged_at = dt.datetime.utcnow()
                ev(p.id, "objective.flagged", f"Objective '{obj.title}' flagged: {obj.flag_reason}")
            # one KPI under each objective
            tgt = rng.choice([50, 100, 200, 500])
            cur = int(tgt * prog / 100)
            db.add(models.KPI(objective_id=obj.id, project_id=p.id,
                              name=f"KPI for objective {o_i+1}",
                              tangible_output="units delivered", unit="units",
                              target_value=tgt, current_value=cur,
                              budget_ceiling=round(budget / n_obj, -2), due_date=due,
                              defined_by=obj.defined_by, defined_role=drole,
                              status="met" if cur >= tgt else "on_track"))

        # 1-3 flags from the bank
        for fl in rng.sample(flag_bank, rng.randint(1, 3)):
            source, detector, severity, title, expl, fstatus = fl
            raiser = "board_head" if source == "board" else "system"
            db.add(models.Flag(project_id=p.id, source=source, detector=detector,
                              severity=severity, title=title, explanation=expl,
                              status=fstatus, raised_by=raiser,
                              escalated_by="monitoring_lead" if fstatus == "escalated" and source != "board" else None))
            ev(p.id, "flag.raised", f"Flag raised: {title}",
               actor=raiser, role="board" if source == "board" else "monitoring")

        # quarterly submissions (the original audit pipeline) so the Dashboard,
        # Case Queue, and Portfolio screens have real data to show.
        exp_cats = ["Salaries", "Equipment", "Travel", "Supplies", "Services"]
        for qi, quarter in enumerate(["2025Q4", "2026Q1"]):
            band_roll = rng.random()
            if band_roll < 0.5:
                risk_band, risk_score = "low", round(rng.uniform(5, 30), 1)
            elif band_roll < 0.8:
                risk_band, risk_score = "medium", round(rng.uniform(35, 60), 1)
            else:
                risk_band, risk_score = "high", round(rng.uniform(65, 92), 1)
            sub_date = today - dt.timedelta(days=rng.randint(10, 90) + qi * 90)
            sub = models.Submission(
                project_id=p.id, quarter=quarter,
                period_start=sub_date - dt.timedelta(days=90), period_end=sub_date,
                submitted_at=sub_date, excel_path="sample",
                status=rng.choice(["pending", "audited", "in_review"]),
                risk_score=risk_score, risk_band=risk_band,
                risk_breakdown={"duplicate": round(rng.uniform(0, 20), 1),
                                "vendor": round(rng.uniform(0, 25), 1),
                                "schedule": round(rng.uniform(0, 20), 1)})
            db.add(sub); db.flush()
            n_exp = rng.randint(4, 9)
            for xi in range(n_exp):
                db.add(models.ReportedExpense(
                    submission_id=sub.id, row_ref=f"Utilization!A{6+xi}",
                    category=rng.choice(exp_cats), description=f"Expense line {xi+1}",
                    vendor_name=rng.choice(vendors),
                    invoice_ref=f"INV-{rng.randint(1000,9999)}",
                    expense_date=sub_date - dt.timedelta(days=rng.randint(1, 80)),
                    amount=round(rng.uniform(500, 12000), 2)))
            # link 0-2 flags to this submission so Case Queue flag counts populate
            if risk_band != "low":
                for fl in rng.sample(flag_bank, rng.randint(1, 2)):
                    source, detector, severity, title, expl, _ = fl
                    if source == "board":
                        continue
                    db.add(models.Flag(project_id=p.id, submission_id=sub.id,
                                      source=source, detector=detector, severity=severity,
                                      title=title, explanation=expl, status="open",
                                      raised_by="system"))
        created += 1

    if created:
        db.commit()
        print(f"seeded {created} bulk sample project(s) (PRJ-2001+)")


def main():
    if len(sys.argv) < 3:
        print("usage: python bootstrap.py <username> <password> [email]")
        sys.exit(1)
    username, password = sys.argv[1], sys.argv[2]
    email = sys.argv[3] if len(sys.argv) > 3 else f"{username}@agency.local"

    db = SessionLocal()

    u = db.query(models.User).filter_by(username=username).first()
    if u:
        u.hashed_password = hash_password(password)
        u.role = models.ROLE_SUPER_ADMIN
        u.is_active = True
        print(f"updated existing user '{username}' -> super_admin")
    else:
        db.add(models.User(username=username, email=email,
                           hashed_password=hash_password(password),
                           display_name="Super Admin",
                           role=models.ROLE_SUPER_ADMIN, is_active=True))
        print(f"created super-admin '{username}'")

    if not db.query(models.FormConfig).filter_by(key="signup").first():
        db.add(models.FormConfig(key="signup", title="Request access", fields=[
            {"name": "full_name", "label": "Full name", "type": "text", "required": True},
            {"name": "organization", "label": "Organization", "type": "text", "required": False},
            {"name": "reason", "label": "Reason for access", "type": "textarea", "required": False},
        ]))
        print("seeded default signup form")

    if not db.query(models.FormConfig).filter_by(key="upload").first():
        db.add(models.FormConfig(key="upload", title="Submit documents", fields=[]))
        print("seeded default upload form")

    if not db.query(models.ReportTemplate).filter_by(key="standard").first():
        db.add(models.ReportTemplate(key="standard", name="Standard Findings Letter",
            description="Full findings grouped by status.",
            layout={"sections": ["summary", "findings", "evidence"], "accent": "#D99A3D",
                    "show_evidence": True}, is_active=True))
        db.add(models.ReportTemplate(key="summary", name="Executive Summary",
            description="Risk score and headline counts only.",
            layout={"sections": ["summary"], "accent": "#161B33",
                    "show_evidence": False}, is_active=True))
        print("seeded default report patterns")

    # Optional: seed one demo user per division so the expanded workflow is
    # usable immediately. Enable with:  python bootstrap.py root pw email --demo
    if "--demo" in sys.argv:
        demo = [("evaluation_lead", models.ROLE_EVALUATION, "Evaluation Lead"),
                ("monitoring_lead", models.ROLE_MONITORING, "Monitoring Lead"),
                ("finance_lead", models.ROLE_FINANCE, "Finance Lead"),
                ("board_head", models.ROLE_BOARD, "Board Head"),
                ("applicant_demo", models.ROLE_USER, "Demo Applicant")]
        for uname, role, disp in demo:
            if not db.query(models.User).filter_by(username=uname).first():
                db.add(models.User(username=uname, email=f"{uname}@agency.local",
                                   hashed_password=hash_password("Demo1234!"),
                                   display_name=disp, role=role, is_active=True,
                                   must_change_password=False))
                print(f"seeded demo {role}: {uname} / Demo1234!")
        db.commit()          # commit users first so the applicant exists for ownership
        seed_sample_projects(db)
        seed_bulk_projects(db, count=20)

    db.commit()
    db.close()
    print("bootstrap complete.")


if __name__ == "__main__":
    main()
