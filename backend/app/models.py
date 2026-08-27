"""ORM models for the audit platform."""
import datetime as dt
from sqlalchemy import (Column, Integer, Float, String, Date, DateTime, Text,
                        ForeignKey, JSON, Boolean)
from sqlalchemy.orm import relationship
from .database import Base


# Role constants -- single source of truth, imported wherever roles are checked.
# The org: a Board (head) over three divisions -- Monitoring, Evaluation,
# Finance -- plus the applicant (user) and the system super-admin.
ROLE_USER = "user"                # applicant / grantee: their own portal only
ROLE_EVALUATION = "evaluation"    # approves proposals/bids, runs meetings, handles escalations
ROLE_MONITORING = "monitoring"    # reviews periodic uploads, runs AI flagging, escalates
ROLE_FINANCE = "finance"          # disburses payments, manages the movable usage bar
ROLE_BOARD = "board"              # head: read-only across everything, can raise flags
ROLE_SUPER_ADMIN = "super_admin"  # DBA: roles, forms, report patterns, live sessions, mail

# "auditor" kept as an alias of evaluation for backward-compat with the old build.
ROLE_AUDITOR = "auditor"

ALL_ROLES = (ROLE_USER, ROLE_EVALUATION, ROLE_MONITORING, ROLE_FINANCE,
             ROLE_BOARD, ROLE_SUPER_ADMIN, ROLE_AUDITOR)

# Division/staff roles (everyone who works inside the org workspace, not applicants).
STAFF_ROLES = (ROLE_EVALUATION, ROLE_MONITORING, ROLE_FINANCE, ROLE_BOARD,
               ROLE_SUPER_ADMIN, ROLE_AUDITOR)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String, unique=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    display_name = Column(String)
    role = Column(String, default=ROLE_USER, index=True)
    is_active = Column(Boolean, default=True)
    # forces a password change on first login for system-generated credentials
    must_change_password = Column(Boolean, default=False)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    # brute-force lockout (see app/security.py) -- independent of IP rate
    # limiting so a credential-stuffing attack that rotates IPs still trips.
    failed_login_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime, nullable=True)


class SignupRequest(Base):
    """A self-service signup. Lands here as 'pending'; a super-admin assigns a
    role and approves, which mints a User + generated credentials (emailed).
    Rejected requests are kept for the audit trail, not deleted."""
    __tablename__ = "signup_requests"
    id = Column(Integer, primary_key=True)
    email = Column(String, index=True)
    form_data = Column(JSON, default=dict)          # everything the dynamic signup form captured
    status = Column(String, default="pending", index=True)   # pending | approved | rejected
    assigned_role = Column(String, nullable=True)
    resulting_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_by = Column(String, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class FormConfig(Base):
    """A super-admin-editable form definition (e.g. the signup form, the upload
    form). `fields` is a JSON list of field descriptors the frontends render
    from -- so fields can change without a redeploy."""
    __tablename__ = "form_configs"
    id = Column(Integer, primary_key=True)
    key = Column(String, unique=True, index=True)   # "signup" | "upload"
    title = Column(String)
    fields = Column(JSON, default=list)             # [{name,label,type,required,options,help}]
    updated_by = Column(String, nullable=True)
    updated_at = Column(DateTime, default=dt.datetime.utcnow)


class ReportTemplate(Base):
    """A report 'pattern' a user can choose when requesting a findings report.
    Super-admin editable. `layout` drives which sections/styling the PDF uses."""
    __tablename__ = "report_templates"
    id = Column(Integer, primary_key=True)
    key = Column(String, unique=True, index=True)
    name = Column(String)
    description = Column(String, default="")
    layout = Column(JSON, default=dict)             # {sections:[...], accent, show_evidence,...}
    is_active = Column(Boolean, default=True)
    updated_by = Column(String, nullable=True)
    updated_at = Column(DateTime, default=dt.datetime.utcnow)


class ActiveSession(Base):
    """One row per issued session token (by jti). Lets the super-admin see who
    is logged in right now, and lets us revoke a session server-side."""
    __tablename__ = "active_sessions"
    id = Column(Integer, primary_key=True)
    jti = Column(String, unique=True, index=True)   # token id, matched against the JWT
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    username = Column(String, index=True)
    role = Column(String)
    ip = Column(String, nullable=True)
    user_agent = Column(String, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    last_seen_at = Column(DateTime, default=dt.datetime.utcnow)
    revoked = Column(Boolean, default=False, index=True)


class AuditLog(Base):
    """Append-only record of privileged actions (role changes, approvals, form
    edits) -- the 'tight security' requirement wants accountability, not just
    prevention."""
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    actor = Column(String, index=True)
    action = Column(String, index=True)
    target = Column(String, nullable=True)
    detail = Column(JSON, default=dict)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    code = Column(String, unique=True, index=True)          # e.g. PRJ-0142
    name = Column(String)
    sector = Column(String)
    program = Column(String)
    total_budget = Column(Float)
    start_date = Column(Date)
    end_date = Column(Date)
    # lifecycle: approved (created from a proposal) → active → completing → closed
    status = Column(String, default="active", index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    origin_proposal_id = Column(Integer, ForeignKey("proposals.id"), nullable=True)
    # close-out artifacts
    final_report_path = Column(String, nullable=True)
    completion_letter_path = Column(String, nullable=True)
    funds_cleared = Column(Boolean, default=False)
    closed_at = Column(DateTime, nullable=True)
    budget_lines = relationship("BudgetLine", back_populates="project")
    submissions = relationship("Submission", back_populates="project")


class BudgetLine(Base):
    __tablename__ = "budget_lines"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    category = Column(String)
    approved_amount = Column(Float)                          # total approved for grant period
    project = relationship("Project", back_populates="budget_lines")


class Submission(Base):
    __tablename__ = "submissions"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    quarter = Column(String, index=True)                     # e.g. 2025Q2
    period_start = Column(Date)
    period_end = Column(Date)
    submitted_at = Column(Date)
    excel_path = Column(String)                              # source utilization report
    status = Column(String, default="pending")               # pending | audited | in_review | closed
    risk_score = Column(Float, default=0.0)
    risk_band = Column(String, default="low")                # low | medium | high
    risk_breakdown = Column(JSON, default=dict)              # explainable component scores
    project = relationship("Project", back_populates="submissions")
    expenses = relationship("ReportedExpense", back_populates="submission")
    invoices = relationship("Invoice", back_populates="submission")
    flags = relationship("Flag", back_populates="submission")


class ReportedExpense(Base):
    """A line item extracted from the Excel utilization report."""
    __tablename__ = "reported_expenses"
    id = Column(Integer, primary_key=True)
    submission_id = Column(Integer, ForeignKey("submissions.id"), index=True)
    row_ref = Column(String)                                 # cell/row in source workbook (traceability)
    category = Column(String)
    description = Column(String)
    vendor_name = Column(String)
    invoice_ref = Column(String)
    expense_date = Column(Date)
    amount = Column(Float)
    matched_invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=True)
    submission = relationship("Submission", back_populates="expenses")


class Invoice(Base):
    """Extracted from a supporting invoice PDF."""
    __tablename__ = "invoices"
    id = Column(Integer, primary_key=True)
    submission_id = Column(Integer, ForeignKey("submissions.id"), index=True)
    file_path = Column(String)
    sha256 = Column(String, index=True)
    vendor_name = Column(String, index=True)
    invoice_number = Column(String, index=True)
    invoice_date = Column(Date)
    amount = Column(Float)
    description = Column(String)
    bid_ref = Column(String, nullable=True)                  # competitive bidding reference if present
    template_id = Column(String)                             # layout fingerprint (for collusion detection)
    extraction_confidence = Column(Float, default=1.0)
    ocr_used = Column(Boolean, default=False)
    submission = relationship("Submission", back_populates="invoices")


class Flag(Base):
    """A single finding. Sources now include performance/KPI + board-raised.
    Escalation spine: monitoring reviews → escalates to evaluation → eval calls
    a meeting or dismisses."""
    __tablename__ = "flags"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    submission_id = Column(Integer, ForeignKey("submissions.id"), nullable=True, index=True)
    progress_upload_id = Column(Integer, ForeignKey("progress_uploads.id"), nullable=True, index=True)
    source = Column(String)               # rule | anomaly | portfolio | performance | kpi | board
    detector = Column(String)             # rule id (R1..) or detector/check name
    severity = Column(String)             # low | medium | high
    title = Column(String)
    explanation = Column(Text)            # human-readable, always populated
    evidence = Column(JSON, default=dict)
    # workflow: open → escalated → meeting_called → confirmed | dismissed
    status = Column(String, default="open", index=True)
    raised_by = Column(String, nullable=True)          # who created it (monitoring/board/system)
    escalated_by = Column(String, nullable=True)       # monitoring user who escalated to eval
    escalated_at = Column(DateTime, nullable=True)
    review_note = Column(Text, nullable=True)
    reviewed_by = Column(String, nullable=True)        # evaluation user who resolved it
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    submission = relationship("Submission", back_populates="flags")


class TrancheRequest(Base):
    """Workflow C: pre-disbursement check result."""
    __tablename__ = "tranche_requests"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    requested_amount = Column(Float)
    requested_at = Column(DateTime, default=dt.datetime.utcnow)
    recommendation = Column(String)                          # green | amber | red
    reasons = Column(JSON, default=list)
    checks = Column(JSON, default=dict)


# ═══════════════════════════════════════════════════════════════════════════
# EXPANDED SCOPE — full project lifecycle: proposals/bids, evaluation, meetings,
# finance disbursement, objectives+KPIs, monitoring uploads, timeline, notify.
# ═══════════════════════════════════════════════════════════════════════════

class Contact(Base):
    """Contact details captured per user and reused on projects. Stored in the
    DB per the requirement; editable by the user, visible to staff."""
    __tablename__ = "contacts"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    organization = Column(String, default="")
    phone = Column(String, default="")
    address = Column(String, default="")
    website = Column(String, default="")
    extra = Column(JSON, default=dict)                       # any dynamic contact fields
    updated_at = Column(DateTime, default=dt.datetime.utcnow)


class Bid(Base):
    """An open call posted by the Board: 'we need X done'. Every user is
    notified and may submit a Proposal against it. A Proposal with no bid_id is
    a user-originated idea instead."""
    __tablename__ = "bids"
    id = Column(Integer, primary_key=True)
    title = Column(String)
    summary = Column(Text, default="")
    budget_ceiling = Column(Float, nullable=True)
    deadline = Column(Date, nullable=True)
    status = Column(String, default="open", index=True)     # open | closed | awarded
    posted_by = Column(String)                              # board username
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class Proposal(Base):
    """A request to start a project. Two origins:
       - proposal: user's own idea (bid_id NULL)
       - bid offer: user's offer against a Board bid (bid_id set)
    Follows the same approval spine either way."""
    __tablename__ = "proposals"
    id = Column(Integer, primary_key=True)
    kind = Column(String, default="proposal", index=True)   # proposal | bid_offer
    bid_id = Column(Integer, ForeignKey("bids.id"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    title = Column(String)
    summary = Column(Text, default="")
    requested_budget = Column(Float, nullable=True)
    form_data = Column(JSON, default=dict)                   # dynamic proposal form answers
    # applicant-defined objectives on the proposal: [{title, description, due_date}]
    # copied into real Objective rows (scope='proposal') when the project is created.
    proposal_objectives = Column(JSON, default=list)
    # spine: submitted → under_review → meeting_scheduled → meeting_done →
    #        approved | rejected  (project is created on approval)
    status = Column(String, default="submitted", index=True)
    decision_note = Column(Text, nullable=True)
    reviewed_by = Column(String, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    meeting_at = Column(DateTime, nullable=True)
    meeting_location = Column(String, nullable=True)
    meeting_outcome = Column(Text, nullable=True)
    resulting_project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class Objective(Base):
    """Top tier of the two-tier goal model. A high-level aim of the project.

    Definable by the applicant (on a proposal, `scope='proposal'`) and by the
    Board (on a live project, `scope='project'`). Each objective carries its own
    timeline (`due_date`) plus a live `progress_pct`. When the due date passes
    and the objective is not complete, the auto-flagger sets `flagged=True` and
    records a one-line `flag_reason`; clicking it in the UI reveals the full
    progress history plus that reason."""
    __tablename__ = "objectives"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    title = Column(String)
    description = Column(Text, default="")
    defined_by = Column(String)                             # username who added it
    defined_role = Column(String)                          # user | board | evaluation
    scope = Column(String, default="project", index=True)  # proposal | project
    # timeline: the applicant/board give each objective a target completion date
    start_date = Column(Date, nullable=True)
    due_date = Column(Date, nullable=True)
    progress_pct = Column(Float, default=0.0)              # 0..100, user-reported
    status = Column(String, default="pending", index=True)  # pending | in_progress | complete
    # auto-flagging when a timeline is missed
    flagged = Column(Boolean, default=False, index=True)
    flag_reason = Column(String, nullable=True)            # brief reason shown on the red flag
    flagged_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    kpis = relationship("KPI", back_populates="objective")
    progress_notes = relationship("ObjectiveProgress", back_populates="objective")


class ObjectiveProgress(Base):
    """A point-in-time progress note for an objective. Builds the history the
    detail view shows when a flagged objective is clicked."""
    __tablename__ = "objective_progress"
    id = Column(Integer, primary_key=True)
    objective_id = Column(Integer, ForeignKey("objectives.id"), index=True)
    progress_pct = Column(Float, default=0.0)
    note = Column(Text, default="")
    reported_by = Column(String)
    reported_role = Column(String)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)
    objective = relationship("Objective", back_populates="progress_notes")


class KPI(Base):
    """Second tier: a measurable proof under an objective. Carries the four
    required attributes -- tangible / measurable / time-bound / financial."""
    __tablename__ = "kpis"
    id = Column(Integer, primary_key=True)
    objective_id = Column(Integer, ForeignKey("objectives.id"), index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    name = Column(String)
    # tangible: what concrete thing (e.g. "wells built", "farmers trained")
    tangible_output = Column(String)
    unit = Column(String, default="")                       # e.g. "wells", "people", "km"
    # measurable: numeric target
    target_value = Column(Float)
    current_value = Column(Float, default=0.0)
    # time-bound: deadline
    due_date = Column(Date, nullable=True)
    # financial-bound: cost ceiling for this KPI
    budget_ceiling = Column(Float, nullable=True)
    spent_to_date = Column(Float, default=0.0)
    defined_by = Column(String)
    defined_role = Column(String)                          # user | evaluation
    status = Column(String, default="on_track", index=True) # on_track | at_risk | behind | met
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    objective = relationship("Objective", back_populates="kpis")


class KPIUpdate(Base):
    """A point-in-time actual reported for a KPI (from a periodic upload).
    Keeps history so progress-over-time is auditable."""
    __tablename__ = "kpi_updates"
    id = Column(Integer, primary_key=True)
    kpi_id = Column(Integer, ForeignKey("kpis.id"), index=True)
    progress_upload_id = Column(Integer, ForeignKey("progress_uploads.id"), nullable=True)
    value = Column(Float)                                    # cumulative actual at this point
    spent = Column(Float, default=0.0)
    note = Column(String, default="")
    reported_by = Column(String)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class Disbursement(Base):
    """A periodic payment released by Finance against a project budget."""
    __tablename__ = "disbursements"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    amount = Column(Float)
    note = Column(String, default="")
    released_by = Column(String)                            # finance username
    released_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class UsageBar(Base):
    """The movable disbursement threshold, per project. Finance sets it; it can
    change mid-project. When cumulative usage crosses `threshold_pct`, the bar
    LOCKS (locked=True) and cannot move until BOTH monitoring and evaluation
    re-approve (mon_ok and eval_ok both true)."""
    __tablename__ = "usage_bars"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), unique=True, index=True)
    threshold_pct = Column(Float, default=80.0)            # movable, per-project
    locked = Column(Boolean, default=False)
    mon_ok = Column(Boolean, default=False)                # monitoring re-approval
    eval_ok = Column(Boolean, default=False)               # evaluation re-approval
    last_changed_by = Column(String, nullable=True)
    updated_at = Column(DateTime, default=dt.datetime.utcnow)


class ProgressUpload(Base):
    """A periodic performance + bills upload by the user during a live project.
    Surfaces on the Monitoring portal; the AI engine flags anomalies on it."""
    __tablename__ = "progress_uploads"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    period_label = Column(String)                          # e.g. "2026-Q1", "Month 3"
    narrative = Column(Text, default="")                   # performance write-up
    objective_ticks = Column(JSON, default=list)           # [objective_id,...] user marked done
    submission_id = Column(Integer, ForeignKey("submissions.id"), nullable=True)  # reuses audit pipeline for bills
    status = Column(String, default="submitted", index=True) # submitted | reviewed | flagged | cleared
    reviewed_by = Column(String, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class TimelineEvent(Base):
    """The project timeline / record system: every meaningful action, who did
    it, when, and a note. Append-only, per project."""
    __tablename__ = "timeline_events"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True, nullable=True)
    proposal_id = Column(Integer, ForeignKey("proposals.id"), index=True, nullable=True)
    kind = Column(String, index=True)                      # e.g. proposal.submitted, disbursement.released
    actor = Column(String)
    actor_role = Column(String)
    summary = Column(String)
    detail = Column(JSON, default=dict)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class Notification(Base):
    """Per-user in-app notification. Also the trigger record for optional email.
    Users get one for project updates and new bids."""
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    kind = Column(String)                                  # bid.new | project.update | flag.escalated ...
    title = Column(String)
    body = Column(Text, default="")
    link = Column(String, default="")                     # optional in-app deep link
    read = Column(Boolean, default=False, index=True)
    emailed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class Phase(Base):
    """A funding phase of a project (Phase 1, Phase 2, ...). The applicant divides
    the total grant across sequential phases; Finance disburses against them. Each
    phase's `planned_amount` is further split across categories (see PhaseCategory)."""
    __tablename__ = "phases"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    name = Column(String)                                   # "Phase 1", "Ph2", ...
    ordinal = Column(Integer, default=1)                    # sort order
    planned_amount = Column(Float, default=0.0)            # total planned for this phase
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    defined_by = Column(String, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    categories = relationship("PhaseCategory", back_populates="phase")


class PhaseCategory(Base):
    """A spending category within a phase (HR, Tech, Hardware, ...) with a planned
    allocation. Actual spending (SpendingRecord) is matched here so we always know
    how much of each category's budget has been used."""
    __tablename__ = "phase_categories"
    id = Column(Integer, primary_key=True)
    phase_id = Column(Integer, ForeignKey("phases.id"), index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    name = Column(String)                                   # HR | Tech | Hardware | ...
    planned_amount = Column(Float, default=0.0)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    phase = relationship("Phase", back_populates="categories")


class SpendingRecord(Base):
    """One actual expense line parsed from an uploaded spending-detail Excel sheet.
    Mapped to a phase + category so the portal can show where and when the money
    was spent, and the timeline records each ingested batch."""
    __tablename__ = "spending_records"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), index=True)
    phase_id = Column(Integer, ForeignKey("phases.id"), nullable=True, index=True)
    category_id = Column(Integer, ForeignKey("phase_categories.id"), nullable=True, index=True)
    phase_name = Column(String, default="")               # raw label from the sheet (traceability)
    category_name = Column(String, default="")
    description = Column(String, default="")
    vendor = Column(String, default="")
    amount = Column(Float, default=0.0)
    spent_on = Column(Date, nullable=True)
    row_ref = Column(String, default="")                  # source cell range
    source_file = Column(String, default="")
    uploaded_by = Column(String, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class MailConfig(Base):
    """SMTP settings for outgoing mail, using a team member's personal mailbox.
    One active config is used to send; password stored as given (see note in
    mailer.py about encrypting at rest for production)."""
    __tablename__ = "mail_configs"
    id = Column(Integer, primary_key=True)
    label = Column(String, default="default")
    smtp_host = Column(String)
    smtp_port = Column(Integer, default=587)
    use_tls = Column(Boolean, default=True)
    username = Column(String)                              # the sender mailbox
    password = Column(String)                             # app password / SMTP password
    from_name = Column(String, default="Audit Desk")
    from_email = Column(String)
    is_active = Column(Boolean, default=True)
    updated_by = Column(String, nullable=True)
    updated_at = Column(DateTime, default=dt.datetime.utcnow)
