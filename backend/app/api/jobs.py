"""Job and criteria management, including the hiring-manager approval gate.

A screening run may only start from an approved criteria version. Editing criteria creates a new
version and clears the approval, so an old approval can never silently cover new requirements.
"""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.database.connection import get_db
from app.database.models import (Assessment, CandidateConsent, CriteriaTemplate, Criterion,
                                 HRActionRequest, HRCase, HRDocument, HRInterview, HumanDecision, Job,
                                 ManagerReview, OfferLetter, OutboxMessage, ScreeningRun, User)
from app.database.versioning import bump_major, bump_minor, format_version
from app.responsible_ai.criteria_policy import review_criteria
from app.services import audit

router = APIRouter(prefix="/jobs", tags=["jobs"])


class CriterionIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    type: Literal["mandatory", "preferred"]
    description: str = Field(default="", max_length=500)
    weight: float = Field(default=1.0, gt=0, le=5)


class JobIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=5000)
    responsibilities: str = Field(default="", max_length=3000)
    required_skills: str = Field(default="", max_length=2000)
    preferred_skills: str = Field(default="", max_length=2000)
    experience_requirements: str = Field(default="", max_length=1000)
    certifications: str = Field(default="", max_length=1000)
    criteria: list[CriterionIn] = Field(min_length=3, max_length=5)  # BRD: 3 to 5 criteria


class JobUpdateIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=5000)
    responsibilities: str = Field(default="", max_length=3000)
    required_skills: str = Field(default="", max_length=2000)
    preferred_skills: str = Field(default="", max_length=2000)
    experience_requirements: str = Field(default="", max_length=1000)
    certifications: str = Field(default="", max_length=1000)
    criteria: list[CriterionIn] | None = Field(default=None, min_length=3, max_length=5)


class CriteriaIn(BaseModel):
    criteria: list[CriterionIn] = Field(min_length=3, max_length=5)


class CriterionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    type: str
    description: str
    weight: float
    job_version: str


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str
    responsibilities: str
    required_skills: str
    preferred_skills: str
    experience_requirements: str
    certifications: str
    status: str
    version: str
    approval_status: str
    approved_by: int | None
    approved_at: datetime | None
    approved_criteria: list | None
    criteria_warnings: list | None
    created_at: datetime
    criteria: list[CriterionOut]

    @field_validator("approved_criteria", mode="before")
    @classmethod
    def normalize_approved_criteria_versions(cls, value):
        if value is None:
            return None
        return [
            {**criterion, "job_version": format_version(criterion.get("job_version", 1))}
            for criterion in value
        ]


def _err(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def _criteria_payload(payload: list[CriterionIn]) -> list[dict]:
    return [c.model_dump() for c in payload]


def _criteria_signature(criteria: list[dict]) -> list[dict]:
    return [
        {
            "name": criterion["name"],
            "type": criterion["type"],
            "description": criterion["description"],
            "weight": float(criterion["weight"]),
        }
        for criterion in criteria
    ]


def _snapshot(job: Job) -> list[dict]:
    return [
        {
            "id": c.id,
            "name": c.name,
            "type": c.type,
            "description": c.description,
            "weight": c.weight,
            "job_version": c.job_version,
        }
        for c in job.criteria
    ]


@router.post("", response_model=JobOut, status_code=201)
def create_job(
    payload: JobIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    criteria = _criteria_payload(payload.criteria)
    review = review_criteria(criteria)
    if review["violations"]:
        raise _err(
            422,
            "criteria_policy_violation",
            "Criteria must be job-related and must not use protected attributes.",
            violations=review["violations"],
        )
    job = Job(
        title=payload.title,
        description=payload.description,
        responsibilities=payload.responsibilities,
        required_skills=payload.required_skills,
        preferred_skills=payload.preferred_skills,
        experience_requirements=payload.experience_requirements,
        certifications=payload.certifications,
        status="active",
        version="1.0",
        approval_status="pending",
        criteria_warnings=review["warnings"],
    )
    job.criteria = [
        Criterion(name=c.name, type=c.type, description=c.description,
                  weight=c.weight, job_version="1.0")
        for c in payload.criteria
    ]
    db.add(job)
    db.commit()
    db.refresh(job)
    audit.record(db, user=user, action="job.create", entity_type="job", entity_id=job.id,
                 detail={"version": job.version})
    db.commit()
    return job


@router.get("", response_model=list[JobOut])
def list_jobs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Job).order_by(Job.id.desc()).all()


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    return job


@router.post("/{job_id}/close", response_model=JobOut)
def close_job(
    job_id: int,
    user: User = Depends(require_roles("recruiter", "hr_operations")),
    db: Session = Depends(get_db),
):
    """Close a job once hiring is finished. Closed jobs cannot accept new candidates."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    if job.status == "closed":
        raise _err(409, "job_already_closed", "This job is already closed.")
    job.status = "closed"
    audit.record(db, user=user, action="job.close", entity_type="job", entity_id=job.id,
                 detail={"title": job.title, "version": job.version})
    db.commit()
    db.refresh(job)
    return job


@router.post("/{job_id}/reopen", response_model=JobOut)
def reopen_job(
    job_id: int,
    user: User = Depends(require_roles("recruiter", "hr_operations")),
    db: Session = Depends(get_db),
):
    """Reopen a closed job so new candidates and screenings can be added again."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    if job.status != "closed":
        raise _err(409, "job_not_closed", "This job is already open.")
    job.status = "active"
    audit.record(db, user=user, action="job.reopen", entity_type="job", entity_id=job.id,
                 detail={"title": job.title, "version": job.version})
    db.commit()
    db.refresh(job)
    return job


@router.delete("/{job_id}", status_code=204)
def delete_job(
    job_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a job and its screening history. Resumes stay in the candidate library.

    This is intentionally a hard delete so a demo environment can be cleaned up. The audit event is
    kept (append-only) and records the title, version and number of deleted screening runs.
    """
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    runs = db.query(ScreeningRun).filter(ScreeningRun.job_id == job.id).all()
    run_ids = [r.id for r in runs]
    # HR applications are linked to both the job and (once screened) a run. Delete them and
    # their children explicitly because the bulk deletes below bypass ORM cascades. Leaving
    # them behind would create ghost applications in HR Operations with a missing job/run.
    hr_case_ids = [
        row[0] for row in db.query(HRCase.id).filter(HRCase.job_id == job.id).all()
    ]
    if hr_case_ids:
        offer_ids = [
            row[0] for row in db.query(OfferLetter.id)
            .filter(OfferLetter.hr_case_id.in_(hr_case_ids)).all()
        ]
        if offer_ids:
            db.query(OutboxMessage).filter(
                OutboxMessage.offer_letter_id.in_(offer_ids)
            ).delete(synchronize_session=False)
            db.query(OfferLetter).filter(OfferLetter.id.in_(offer_ids)).delete(
                synchronize_session=False
            )
        db.query(OutboxMessage).filter(OutboxMessage.hr_case_id.in_(hr_case_ids)).delete(
            synchronize_session=False
        )
        db.query(HRActionRequest).filter(
            HRActionRequest.hr_case_id.in_(hr_case_ids)
        ).delete(synchronize_session=False)
        db.query(HRDocument).filter(HRDocument.hr_case_id.in_(hr_case_ids)).delete(
            synchronize_session=False
        )
        db.query(HRInterview).filter(HRInterview.hr_case_id.in_(hr_case_ids)).delete(
            synchronize_session=False
        )
        db.query(CandidateConsent).filter(
            CandidateConsent.hr_case_id.in_(hr_case_ids)
        ).delete(synchronize_session=False)
        db.query(HRCase).filter(HRCase.id.in_(hr_case_ids)).delete(
            synchronize_session=False
        )
    if run_ids:
        db.query(OutboxMessage).filter(OutboxMessage.screening_run_id.in_(run_ids)).delete(
            synchronize_session=False
        )
        db.query(HRActionRequest).filter(
            HRActionRequest.screening_run_id.in_(run_ids)
        ).delete(synchronize_session=False)
        db.query(ManagerReview).filter(ManagerReview.screening_run_id.in_(run_ids)).delete(
            synchronize_session=False
        )
        db.query(Assessment).filter(Assessment.screening_run_id.in_(run_ids)).delete(
            synchronize_session=False
        )
        db.query(HumanDecision).filter(HumanDecision.screening_run_id.in_(run_ids)).delete(
            synchronize_session=False
        )
        db.query(ScreeningRun).filter(ScreeningRun.id.in_(run_ids)).delete(
            synchronize_session=False
        )
    # The rubric library outlives a job; keep the saved versions but clear the source link.
    db.query(CriteriaTemplate).filter(CriteriaTemplate.job_id == job.id).update(
        {CriteriaTemplate.job_id: None}, synchronize_session=False
    )
    title, version = job.title, job.version
    db.query(Criterion).filter(Criterion.job_id == job.id).delete(synchronize_session=False)
    db.delete(job)
    audit.record(db, user=user, action="job.delete", entity_type="job", entity_id=job_id,
                 detail={"title": title, "version": version, "deleted_runs": len(run_ids),
                         "deleted_applications": len(hr_case_ids)})
    db.commit()
    return None


@router.post("/{job_id}/approve", response_model=JobOut)
def approve_job(
    job_id: int,
    user: User = Depends(require_roles("hiring_manager")),
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    review = review_criteria(_snapshot(job))
    if review["violations"]:
        raise _err(
            422,
            "criteria_policy_violation",
            "Criteria contain prohibited attributes and cannot be approved.",
            violations=review["violations"],
        )
    job.approval_status = "approved"
    job.approved_by = user.id
    job.approved_at = datetime.now(timezone.utc)
    job.approved_criteria = _snapshot(job)
    job.criteria_warnings = review["warnings"]
    audit.record(db, user=user, action="job.approve", entity_type="job", entity_id=job.id,
                 detail={"version": job.version})
    db.commit()
    db.refresh(job)
    return job


@router.put("/{job_id}", response_model=JobOut)
def update_job(
    job_id: int,
    payload: JobUpdateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Minor-version job-detail edits; major-version criteria edits invalidate approval."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")

    detail_fields = (
        "title", "description", "responsibilities", "required_skills",
        "preferred_skills", "experience_requirements", "certifications",
    )
    details_changed = any(
        getattr(job, field) != getattr(payload, field) for field in detail_fields
    )
    for field in detail_fields:
        setattr(job, field, getattr(payload, field))

    criteria_changed = False
    if payload.criteria is not None:
        new_payload = _criteria_payload(payload.criteria)
        old_payload = _snapshot(job)
        normalized_new = _criteria_signature(new_payload)
        normalized_old = _criteria_signature(old_payload)
        criteria_changed = normalized_new != normalized_old
        if criteria_changed:
            review = review_criteria(new_payload)
            if review["violations"]:
                raise _err(422, "criteria_policy_violation", "Criteria contain prohibited attributes.",
                           violations=review["violations"])
            job.version = bump_major(job.version)
            job.approval_status = "pending"
            job.approved_by = None
            job.approved_at = None
            job.approved_criteria = None
            job.criteria_warnings = review["warnings"]
            job.criteria = [
                Criterion(name=c.name, type=c.type, description=c.description,
                          weight=c.weight, job_version=job.version)
                for c in payload.criteria
            ]
        else:
            # Still refresh warnings from current criteria in case policy logic changes.
            job.criteria_warnings = review_criteria(_snapshot(job))["warnings"]

    if details_changed and not criteria_changed:
        job.version = bump_minor(job.version)
        for criterion in job.criteria:
            criterion.job_version = job.version
        if job.approval_status == "approved":
            job.approved_criteria = _snapshot(job)

    audit.record(db, user=user, action="job.update", entity_type="job", entity_id=job.id,
                 detail={"version": job.version, "criteria_changed": criteria_changed,
                         "details_changed": details_changed})
    db.commit()
    db.refresh(job)
    return job


@router.put("/{job_id}/criteria", response_model=JobOut)
def revise_criteria(
    job_id: int,
    body: CriteriaIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new criteria version. The previous approval is invalidated by design."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    if not (3 <= len(body.criteria) <= 5):
        raise _err(422, "criteria_count", "A job must have between 3 and 5 criteria.")
    criteria = _criteria_payload(body.criteria)
    if _criteria_signature(criteria) == _criteria_signature(_snapshot(job)):
        return job
    review = review_criteria(criteria)
    if review["violations"]:
        raise _err(422, "criteria_policy_violation", "Criteria contain prohibited attributes.",
                   violations=review["violations"])
    job.version = bump_major(job.version)
    job.approval_status = "pending"
    job.approved_by = None
    job.approved_at = None
    job.approved_criteria = None
    job.criteria_warnings = review["warnings"]
    job.criteria = [
        Criterion(name=c.name, type=c.type, description=c.description,
                  weight=c.weight, job_version=job.version)
        for c in body.criteria
    ]
    audit.record(db, user=user, action="job.criteria_revise", entity_type="job", entity_id=job.id,
                 detail={"version": job.version})
    db.commit()
    db.refresh(job)
    return job
