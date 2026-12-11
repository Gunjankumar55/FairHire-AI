"""SQLAlchemy tables for FairHire's recruitment and HR operations workflows."""
from datetime import date, datetime, timezone

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base
from app.database.versioning import SemanticVersionCode


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """Demo identity with role-backed defaults and optional administrator-set permissions."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(30))  # Internal workflow capability.
    roles: Mapped[list] = mapped_column(JSON, default=list)
    permissions: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    responsibilities: Mapped[str] = mapped_column(Text, default="")
    required_skills: Mapped[str] = mapped_column(Text, default="")
    preferred_skills: Mapped[str] = mapped_column(Text, default="")
    experience_requirements: Mapped[str] = mapped_column(Text, default="")
    certifications: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    # Minor versions track job-detail edits; major versions track screening-criteria changes.
    version: Mapped[str] = mapped_column(SemanticVersionCode(), default="1.0")
    # Hiring-manager approval (BRD 5.1): only approved criteria may be screened.
    approval_status: Mapped[str] = mapped_column(String(20), default="pending")
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_criteria: Mapped[list | None] = mapped_column(JSON, nullable=True)
    criteria_warnings: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    criteria: Mapped[list["Criterion"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="Criterion.id"
    )


class Criterion(Base):
    __tablename__ = "criteria"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    job_version: Mapped[str] = mapped_column(SemanticVersionCode(), default="1.0")
    name: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(20))  # mandatory | preferred
    description: Mapped[str] = mapped_column(Text, default="")
    weight: Mapped[float] = mapped_column(Float, default=1.0)

    job: Mapped[Job] = relationship(back_populates="criteria")


class Candidate(Base):
    __tablename__ = "candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(200))  # synthetic names only
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    resumes: Mapped[list["Resume"]] = relationship(back_populates="candidate")


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"))
    original_filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    page_count: Mapped[int] = mapped_column(Integer)
    extracted_text: Mapped[str] = mapped_column(Text)
    pages: Mapped[list] = mapped_column(JSON)      # [{page, text}]
    sections: Mapped[list] = mapped_column(JSON)   # [{name, pages, text}]
    injection_flags: Mapped[list] = mapped_column(JSON, default=list)
    # Links the recruiter explicitly supplies when the resume does not contain them.
    extra_links: Mapped[list] = mapped_column(JSON, default=list)
    parse_status: Mapped[str] = mapped_column(String(20), default="parsed")
    # recruiter_upload | candidate_upload — kept for provenance and candidate portal corrections.
    source: Mapped[str] = mapped_column(String(30), default="recruiter_upload")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    candidate: Mapped[Candidate] = relationship(back_populates="resumes")


class ResumeChunk(Base):
    """One searchable piece of a resume. Kept in SQL (not only in the vector DB) so every
    piece of evidence can be traced and audited later."""

    __tablename__ = "resume_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    resume_id: Mapped[int] = mapped_column(ForeignKey("resumes.id"), index=True)
    chunk_uid: Mapped[str] = mapped_column(String(50), index=True)  # e.g. r12_c3 (also the Chroma id)
    chunk_index: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(50))
    page: Mapped[int] = mapped_column(Integer)         # page where the chunk starts
    pages: Mapped[str] = mapped_column(String(50))     # "1,2"
    text: Mapped[str] = mapped_column(Text)
    embedding_model: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScreeningRun(Base):
    """One resume assessed against one approved criteria version, plus its workflow metadata."""

    __tablename__ = "screening_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    resume_id: Mapped[int] = mapped_column(ForeignKey("resumes.id"))
    criteria_version: Mapped[str] = mapped_column(SemanticVersionCode())
    status: Mapped[str] = mapped_column(String(24), default="created", index=True)
    pipeline_stage: Mapped[str | None] = mapped_column(String(30), nullable=True)
    graph_thread_id: Mapped[str] = mapped_column(String(80), unique=True)

    embedding_model: Mapped[str] = mapped_column(String(120), default="")
    llm_provider: Mapped[str] = mapped_column(String(40), default="")
    llm_model: Mapped[str] = mapped_column(String(120), default="")
    prompt_version: Mapped[str] = mapped_column(String(40), default="assessment-v2")
    top_k: Mapped[int] = mapped_column(Integer, default=3)
    retrieval_candidate_k: Mapped[int] = mapped_column(Integer, default=10)

    retrieved_evidence: Mapped[list | None] = mapped_column(JSON, nullable=True)
    assessment_history: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Immutable snapshots used by the candidate detail view and final report. They ensure a run
    # remains explainable even after the job is edited and its criteria version changes.
    criteria_snapshot: Mapped[list | None] = mapped_column(JSON, nullable=True)
    llm_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    validation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_recommendation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    evidence_coverage: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_coverage_detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    privacy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    timings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    errors: Mapped[list | None] = mapped_column(JSON, nullable=True)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    reanalysis_count: Mapped[int] = mapped_column(Integer, default=0)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    assessments: Mapped[list["Assessment"]] = relationship(
        back_populates="screening_run", cascade="all, delete-orphan", order_by="Assessment.id"
    )
    decision: Mapped["HumanDecision | None"] = relationship(
        back_populates="screening_run", cascade="all, delete-orphan", uselist=False
    )
    hr_case: Mapped["HRCase | None"] = relationship(
        back_populates="screening_run", cascade="all, delete-orphan", uselist=False
    )


class Assessment(Base):
    """One criterion-level result. Evidence ids point at real ResumeChunk rows."""

    __tablename__ = "assessments"

    id: Mapped[int] = mapped_column(primary_key=True)
    screening_run_id: Mapped[int] = mapped_column(ForeignKey("screening_runs.id"), index=True)
    criterion_id: Mapped[int] = mapped_column(ForeignKey("criteria.id"))
    criterion_name: Mapped[str] = mapped_column(String(100))
    criterion_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30))
    supporting_text: Mapped[str] = mapped_column(Text, default="")
    evidence_chunk_ids: Mapped[list] = mapped_column(JSON, default=list)
    page_refs: Mapped[list] = mapped_column(JSON, default=list)
    section_refs: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    explanation: Mapped[str] = mapped_column(Text, default="")
    missing_or_uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    contradictory_evidence: Mapped[bool] = mapped_column(Boolean, default=False)
    validation_flags: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    screening_run: Mapped[ScreeningRun] = relationship(back_populates="assessments")


class HumanDecision(Base):
    """The reviewer's final, authoritative decision. The AI recommendation is stored separately
    on ScreeningRun and is never overwritten."""

    __tablename__ = "human_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    screening_run_id: Mapped[int] = mapped_column(
        ForeignKey("screening_runs.id"), unique=True
    )
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(30))          # accept | override
    final_decision: Mapped[str] = mapped_column(String(30))  # shortlist | interview | selected | hold | reject
    original_recommendation: Mapped[str] = mapped_column(String(120))
    rationale: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    screening_run: Mapped[ScreeningRun] = relationship(back_populates="decision")


class HRCase(Base):
    """HR coordination state for one job application; recruiter decisions remain authoritative."""

    __tablename__ = "hr_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    screening_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("screening_runs.id"), unique=True, index=True, nullable=True
    )
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    resume_id: Mapped[int] = mapped_column(ForeignKey("resumes.id"), index=True)
    application_status: Mapped[str] = mapped_column(String(30), default="applied", index=True)
    screening_excluded: Mapped[bool] = mapped_column(Boolean, default=False)
    # Contact details submitted through a public job application link (empty for recruiter uploads).
    applicant_name: Mapped[str] = mapped_column(String(200), default="")
    applicant_email: Mapped[str] = mapped_column(String(200), default="")
    applicant_phone: Mapped[str] = mapped_column(String(40), default="")
    applicant_note: Mapped[str] = mapped_column(Text, default="")
    application_source: Mapped[str] = mapped_column(String(30), default="recruiter_upload")

    offer_status: Mapped[str] = mapped_column(String(30), default="not_started")
    offer_subject: Mapped[str] = mapped_column(String(200), default="")
    offer_body: Mapped[str] = mapped_column(Text, default="")
    offer_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    offer_compensation: Mapped[str] = mapped_column(String(200), default="")
    offer_location: Mapped[str] = mapped_column(String(200), default="")
    offer_employment_type: Mapped[str] = mapped_column(String(100), default="")
    offer_created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    offer_approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    offer_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    offer_approval_note: Mapped[str] = mapped_column(Text, default="")
    offer_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    offer_delivery_mode: Mapped[str] = mapped_column(String(20), default="simulated")
    offer_response: Mapped[str] = mapped_column(String(20), default="pending")

    background_status: Mapped[str] = mapped_column(String(20), default="not_started")
    bank_details_received: Mapped[bool] = mapped_column(Boolean, default=False)
    joining_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    joining_subject: Mapped[str] = mapped_column(String(200), default="")
    joining_body: Mapped[str] = mapped_column(Text, default="")
    joining_letter_status: Mapped[str] = mapped_column(String(30), default="not_started")
    joining_created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    joining_approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    joining_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    joining_approval_note: Mapped[str] = mapped_column(Text, default="")
    joining_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    joining_delivery_mode: Mapped[str] = mapped_column(String(20), default="simulated")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    screening_run: Mapped[ScreeningRun | None] = relationship(back_populates="hr_case")
    interview: Mapped["HRInterview | None"] = relationship(
        back_populates="hr_case", cascade="all, delete-orphan", uselist=False
    )
    documents: Mapped[list["HRDocument"]] = relationship(
        back_populates="hr_case", cascade="all, delete-orphan", order_by="HRDocument.id"
    )


class CandidateInvite(Base):
    """A private, expiring magic link for one candidate application.

    Only the SHA-256 hash of the token is stored; the raw token is returned once to the recruiter.
    """

    __tablename__ = "candidate_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    hr_case_id: Mapped[int] = mapped_column(ForeignKey("hr_cases.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_opened_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    hr_case: Mapped[HRCase] = relationship()


class JobApplicationInvite(Base):
    """A public, expiring link that lets candidates apply to one approved job themselves."""

    __tablename__ = "job_application_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # Raw token kept so the same public URL can be shown again after a page reload.
    token_value: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_opened_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    job: Mapped[Job] = relationship()


class CandidateConsent(Base):
    """Versioned consent for candidate data processing, separate from the resume itself."""

    __tablename__ = "candidate_consents"
    __table_args__ = (UniqueConstraint("hr_case_id", "purpose"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    hr_case_id: Mapped[int] = mapped_column(ForeignKey("hr_cases.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(80), default="recruitment_screening")
    policy_version: Mapped[str] = mapped_column(String(40))
    text_hash: Mapped[str] = mapped_column(String(64))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(300), default="")

    hr_case: Mapped[HRCase] = relationship()


class CandidateRequest(Base):
    """A candidate correction/review request routed to the recruiting team."""

    __tablename__ = "candidate_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    hr_case_id: Mapped[int] = mapped_column(ForeignKey("hr_cases.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # correction | review
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    resolution_note: Mapped[str] = mapped_column(Text, default="")
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    hr_case: Mapped[HRCase] = relationship()


class HRInterview(Base):
    __tablename__ = "hr_interviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    hr_case_id: Mapped[int] = mapped_column(ForeignKey("hr_cases.id"), unique=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    mode: Mapped[str] = mapped_column(String(20))
    interviewer: Mapped[str] = mapped_column(String(160))
    recipient: Mapped[str] = mapped_column(String(200))
    invitation_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_mode: Mapped[str] = mapped_column(String(20), default="simulated")
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    hr_case: Mapped[HRCase] = relationship(back_populates="interview")


class HRDocument(Base):
    __tablename__ = "hr_documents"
    __table_args__ = (UniqueConstraint("hr_case_id", "document_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    hr_case_id: Mapped[int] = mapped_column(ForeignKey("hr_cases.id"), index=True)
    document_type: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(120))
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    rejection_reason: Mapped[str] = mapped_column(Text, default="")
    request_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_mode: Mapped[str] = mapped_column(String(20), default="simulated")
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    hr_case: Mapped[HRCase] = relationship(back_populates="documents")


class CriteriaTemplate(Base):
    """A reusable, versioned snapshot of an approved criterion set (rubric library)."""

    __tablename__ = "criteria_templates"
    __table_args__ = (UniqueConstraint("name", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    criteria: Mapped[list] = mapped_column(JSON)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OfferLetter(Base):
    """DB-backed offer draft and approval state.

    Status values: PENDING_MANAGER_APPROVAL, MANAGER_APPROVED, CHANGES_REQUESTED,
    SENT_TO_CANDIDATE. HRCase keeps a copy of the main fields for the existing workflow views.
    """

    __tablename__ = "offer_letters"

    id: Mapped[int] = mapped_column(primary_key=True)
    hr_case_id: Mapped[int] = mapped_column(ForeignKey("hr_cases.id"), unique=True, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    subject: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    employment_type: Mapped[str] = mapped_column(String(100), default="")
    location: Mapped[str] = mapped_column(String(200), default="")
    compensation: Mapped[str] = mapped_column(String(200), default="")
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    status: Mapped[str] = mapped_column(String(40), default="PENDING_MANAGER_APPROVAL")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class OutboxMessage(Base):
    """Locally stored rendered message. No SMTP server is required for the demo outbox."""

    __tablename__ = "outbox_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    offer_letter_id: Mapped[int | None] = mapped_column(
        ForeignKey("offer_letters.id"), nullable=True, index=True
    )
    hr_case_id: Mapped[int | None] = mapped_column(ForeignKey("hr_cases.id"), nullable=True)
    screening_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("screening_runs.id"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(40), default="offer")
    recipient: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="SENT_TO_CANDIDATE")
    delivery_mode: Mapped[str] = mapped_column(String(20), default="simulated")
    attachment_filename: Mapped[str] = mapped_column(String(200), default="")
    attachment_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class HRActionRequest(Base):
    """A recruiter task handed to HR Operations, highlighted on the HR dashboard."""

    __tablename__ = "hr_action_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    hr_case_id: Mapped[int] = mapped_column(ForeignKey("hr_cases.id"), index=True)
    screening_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("screening_runs.id"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(20), default="normal")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolution_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ManagerReview(Base):
    """Legacy digest reviews retained for compatibility with existing database files."""

    __tablename__ = "manager_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    screening_run_id: Mapped[int] = mapped_column(
        ForeignKey("screening_runs.id"), unique=True, index=True
    )
    manager_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(20))  # approve | flag
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(30), default="")
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(40), default="")
    outcome: Mapped[str] = mapped_column(String(30), default="success")
    correlation_id: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelUsageEvent(Base):
    """Provider-reported token usage for one model operation."""

    __tablename__ = "model_usage_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(160), default="")
    operation: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    request_count: Mapped[int] = mapped_column(Integer, default=1)
    screening_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("screening_runs.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ModelUsageLimit(Base):
    """Administrator-configured warning thresholds; zero means no warning threshold."""

    __tablename__ = "model_usage_limits"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    daily_token_limit: Mapped[int] = mapped_column(Integer, default=0)
    monthly_token_limit: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
