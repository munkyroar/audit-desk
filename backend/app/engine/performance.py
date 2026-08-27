"""Performance / KPI monitoring — the new flagging layer added on top of the
existing financial engine (rules.py + anomalies.py).

Where the financial engine asks "is this spending suspicious?", this layer asks
"is this project actually delivering on time and on budget?" It compares each
KPI's actuals against its four attributes — tangible output, measurable target,
time-bound deadline, financial ceiling — and raises Flags when a project is
behind, at risk, or overspending relative to progress.

Everything here is deterministic and explainable: every flag says exactly which
number tripped it, so monitoring/evaluation staff can act on it.
"""
import datetime as dt

from .. import models


def _pct(n, d):
    return (n / d * 100.0) if d else 0.0


def _time_elapsed_pct(project):
    """How far through the project timeline we are, 0-100."""
    if not project or not project.start_date or not project.end_date:
        return None
    total = (project.end_date - project.start_date).days
    if total <= 0:
        return None
    gone = (dt.date.today() - project.start_date).days
    return max(0.0, min(100.0, _pct(gone, total)))


def assess_kpi(kpi, project):
    """Return (new_status, flags) for one KPI. flags is a list of dicts ready to
    become Flag rows. Pure function — no DB writes."""
    flags = []
    progress_pct = _pct(kpi.current_value or 0, kpi.target_value or 0) if kpi.target_value else 0.0

    # 1. target already met
    if kpi.target_value and (kpi.current_value or 0) >= kpi.target_value:
        return "met", flags

    status = "on_track"
    elapsed = _time_elapsed_pct(project)

    # 2. schedule check — progress lagging behind time elapsed
    if elapsed is not None:
        gap = elapsed - progress_pct
        if gap >= 40:
            status = "behind"
            flags.append(dict(
                source="kpi", detector="schedule_lag", severity="high",
                title=f"KPI '{kpi.name}' is well behind schedule",
                explanation=(f"{elapsed:.0f}% of the project timeline has elapsed but only "
                             f"{progress_pct:.0f}% of the target ({kpi.current_value:g}/"
                             f"{kpi.target_value:g} {kpi.unit}) is met."),
                evidence=dict(elapsed_pct=round(elapsed, 1), progress_pct=round(progress_pct, 1),
                              target=kpi.target_value, current=kpi.current_value, unit=kpi.unit)))
        elif gap >= 20:
            status = "at_risk"
            flags.append(dict(
                source="kpi", detector="schedule_slip", severity="medium",
                title=f"KPI '{kpi.name}' is at risk of slipping",
                explanation=(f"{elapsed:.0f}% of time elapsed vs {progress_pct:.0f}% of target met."),
                evidence=dict(elapsed_pct=round(elapsed, 1), progress_pct=round(progress_pct, 1))))

    # 3. deadline passed but not met
    if kpi.due_date and dt.date.today() > kpi.due_date and progress_pct < 100:
        status = "behind"
        flags.append(dict(
            source="kpi", detector="deadline_missed", severity="high",
            title=f"KPI '{kpi.name}' missed its deadline",
            explanation=(f"Due {kpi.due_date} but only {progress_pct:.0f}% complete."),
            evidence=dict(due_date=str(kpi.due_date), progress_pct=round(progress_pct, 1))))

    # 4. financial check — spend outpacing delivery
    if kpi.budget_ceiling:
        spend_pct = _pct(kpi.spent_to_date or 0, kpi.budget_ceiling)
        if spend_pct > 100:
            status = "at_risk" if status == "on_track" else status
            flags.append(dict(
                source="kpi", detector="budget_overrun", severity="high",
                title=f"KPI '{kpi.name}' has exceeded its budget",
                explanation=(f"Spent {kpi.spent_to_date:g} against a ceiling of "
                             f"{kpi.budget_ceiling:g} ({spend_pct:.0f}%)."),
                evidence=dict(spent=kpi.spent_to_date, ceiling=kpi.budget_ceiling,
                              spend_pct=round(spend_pct, 1))))
        elif spend_pct - progress_pct >= 30:
            # burning money faster than producing output
            if status == "on_track":
                status = "at_risk"
            flags.append(dict(
                source="kpi", detector="spend_outpaces_progress", severity="medium",
                title=f"KPI '{kpi.name}': spend is outpacing progress",
                explanation=(f"{spend_pct:.0f}% of budget used but only {progress_pct:.0f}% of "
                             f"the target delivered."),
                evidence=dict(spend_pct=round(spend_pct, 1), progress_pct=round(progress_pct, 1))))

    return status, flags


def assess_project_performance(db, project):
    """Run KPI assessment across a whole project, update each KPI's status, and
    persist any new performance Flags. Returns the list of created Flag rows."""
    created = []
    kpis = db.query(models.KPI).filter_by(project_id=project.id).all()
    for kpi in kpis:
        new_status, flags = assess_kpi(kpi, project)
        kpi.status = new_status
        for f in flags:
            # de-dupe: don't re-raise an identical open flag for the same KPI+detector
            existing = (db.query(models.Flag)
                        .filter_by(project_id=project.id, detector=f["detector"],
                                   title=f["title"], status="open").first())
            if existing:
                continue
            flag = models.Flag(project_id=project.id, raised_by="system",
                               status="open", **f)
            db.add(flag)
            created.append(flag)
    db.commit()
    return created


def assess_objective(obj):
    """Pure check for one objective's timeline. Returns (flagged, reason).

    An objective is flagged red when its due date has passed and it is not yet
    complete. The reason is a short human line (how overdue, how far along) that
    surfaces on the flag and in the detail view.
    """
    if obj.status == "complete":
        return False, None
    if not obj.due_date:
        return False, None
    today = dt.date.today()
    if today <= obj.due_date:
        return False, None
    overdue_days = (today - obj.due_date).days
    prog = obj.progress_pct or 0.0
    return True, (f"Overdue by {overdue_days} day{'s' if overdue_days != 1 else ''}; "
                  f"{prog:.0f}% complete (due {obj.due_date}).")


def assess_objectives(db, project, actor="system"):
    """Flag/unflag every objective on a project based on its timeline, log a
    timeline event the first time an objective trips, and return the summary."""
    objectives = db.query(models.Objective).filter_by(project_id=project.id).all()
    changed = []
    for obj in objectives:
        flagged, reason = assess_objective(obj)
        was = bool(obj.flagged)
        obj.flagged = flagged
        obj.flag_reason = reason
        if flagged and not was:
            obj.flagged_at = dt.datetime.utcnow()
            changed.append(obj)
        elif not flagged:
            obj.flagged_at = obj.flagged_at if obj.status == "complete" else None
    if changed:
        # local import avoids a cycle (services imports models only)
        from ..services import log_event
        for obj in changed:
            log_event(db, "objective.flagged", actor, "system",
                      f"Objective '{obj.title}' flagged: {obj.flag_reason}",
                      project_id=project.id, commit=False)
    db.commit()
    return objectives


def objective_completion(db, project):
    """Roll KPI status up into objective status, run the timeline flag check,
    and return a completion summary for the checklist UI."""
    objectives = db.query(models.Objective).filter_by(project_id=project.id).all()
    out = []
    for obj in objectives:
        kpis = db.query(models.KPI).filter_by(objective_id=obj.id).all()
        met = sum(1 for k in kpis if k.status == "met")
        total = len(kpis)
        # an objective completes when it has KPIs and all are met, OR the user
        # has driven its self-reported progress to 100%.
        if ((total and met == total) or (obj.progress_pct or 0) >= 100) \
                and obj.status != "complete":
            obj.status = "complete"
            obj.completed_at = dt.datetime.utcnow()
            obj.flagged = False
            obj.flag_reason = None
        # timeline flag check
        flagged, reason = assess_objective(obj)
        obj.flagged = flagged
        obj.flag_reason = reason
        out.append(dict(objective_id=obj.id, title=obj.title, status=obj.status,
                        kpis_met=met, kpis_total=total,
                        flagged=obj.flagged, flag_reason=obj.flag_reason,
                        progress_pct=obj.progress_pct or 0.0,
                        due_date=str(obj.due_date) if obj.due_date else None))
    db.commit()
    return out
