"""SQLAlchemy tables for the FairHire AI prototype.

Kept deliberately small: User, Job (with versioned + approved criteria), Candidate, Resume,
ResumeChunk, ScreeningRun, Assessment, HumanDecision and AuditEvent. A screening run stores the
exact criteria version, model/embedding configuration and evidence it used so a report can always
be explained after the fact.
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """Demo identity. Roles are the only permission source - the frontend cannot grant them."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(30))  # recruiter | hiring_manager | compliance | system_admin
    roles: Mapped[list] = mapped_column(JSON, default=list)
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
    # Criteria are versioned: a screening run must remember which version it used.
    version: Mapped[int] = mapped_column(Integer, default=1)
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
    job_version: Mapped[int] = mapped_column(Integer, default=1)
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
    sha256: Mapped[str] = mapped_column(String(64), index=True)  # basis for duplicate detection later
    page_count: Mapped[int] = mapped_column(Integer)
    extracted_text: Mapped[str] = mapped_column(Text)
    pages: Mapped[list] = mapped_column(JSON)      # [{page, text}]
    sections: Mapped[list] = mapped_column(JSON)   # [{name, pages, text}]
    injection_flags: Mapped[list] = mapped_column(JSON, default=list)
    # Links the recruiter explicitly supplies when the resume does not contain them.
    extra_links: Mapped[list] = mapped_column(JSON, default=list)
    parse_status: Mapped[str] = mapped_column(String(20), default="parsed")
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
    criteria_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), default="created", index=True)
    pipeline_stage: Mapped[str | None] = mapped_column(String(30), nullable=True)
    pipeline_stage_note: Mapped[str] = mapped_column(Text, default="")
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
    final_decision: Mapped[str] = mapped_column(String(30))  # shortlist | interview | hold | reject
    original_recommendation: Mapped[str] = mapped_column(String(120))
    rationale: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    screening_run: Mapped[ScreeningRun] = relationship(back_populates="decision")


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
