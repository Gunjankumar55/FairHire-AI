"""Public job application links.

An approved job can be shared as a private, expiring link. The candidate opens it without a
FairHire login, reads the approved requirements, consents, and uploads a resume. The resulting
application appears in the normal recruiter pipeline and can be screened like any other resume.
"""
import hashlib
import math
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import require_roles
from app.database.connection import get_db
from app.database.models import (Candidate, CandidateConsent, HRCase, Job,
                                 JobApplicationInvite, Resume, User)
from app.responsible_ai.content_safety import detect_prompt_injection
from app.services import audit
from app.services.candidate_consent import (CONSENT_POLICY_VERSION, CONSENT_PURPOSE,
                                           CONSENT_TEXT, CONSENT_TEXT_HASH)
from app.services.pdf_parser import ResumeParseError, parse_pdf

router = APIRouter(tags=["job-applications"])

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE = re.compile(r"^[0-9+()\-\s]{6,40}$")


class ApplicationLinkIn(BaseModel):
    expires_in_days: int = Field(default=7, ge=1, le=365)


class ApplicationLinkOut(BaseModel):
    url: str
    expires_at: str
    expires_in_days: int
    job_title: str
    version: str
    reused: bool = False


class ApplicationLinkStatus(BaseModel):
    active: bool
    url: str | None = None
    expires_at: str | None = None
    expires_in_days: int | None = None
    job_title: str | None = None
    version: str | None = None
    reused: bool = False


def _err(status: int, code: str, message: str):
    from fastapi import HTTPException

    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _invite(db: Session, token: str) -> JobApplicationInvite:
    invite = (
        db.query(JobApplicationInvite)
        .filter(JobApplicationInvite.token_hash == _hash_token(token))
        .first()
    )
    if not invite or invite.status != "active":
        raise _err(404, "application_link_not_found",
                   "This job application link is invalid or has been revoked.")
    if _aware(invite.expires_at) < datetime.now(timezone.utc):
        invite.status = "expired"
        db.commit()
        raise _err(410, "application_link_expired",
                   "This job application link has expired. Ask the recruiting team for a new one.")
    return invite


def _invite_job(db: Session, invite: JobApplicationInvite) -> Job:
    job = db.get(Job, invite.job_id)
    if not job:
        raise _err(404, "job_not_found", "The job for this link no longer exists.")
    if job.approval_status != "approved":
        raise _err(409, "criteria_not_approved",
                   "This job is not currently accepting applications because its criteria are not approved.")
    if job.status == "closed":
        raise _err(409, "job_closed", "This job is closed and is not accepting new applications.")
    return job


def _active_invites(db: Session, job_id: int) -> list[JobApplicationInvite]:
    return (
        db.query(JobApplicationInvite)
        .filter(JobApplicationInvite.job_id == job_id,
                JobApplicationInvite.status == "active")
        .order_by(JobApplicationInvite.created_at.desc())
        .all()
    )


def _remaining_days(expires_at: datetime, now: datetime) -> int:
    seconds = max((_aware(expires_at) - now).total_seconds(), 1)
    return max(1, math.ceil(seconds / 86400))


def _link_payload(job: Job, invite: JobApplicationInvite, *, reused: bool) -> dict:
    now = datetime.now(timezone.utc)
    return {
        "url": f"{settings.frontend_base_url}/apply/{invite.token_value}",
        "expires_at": invite.expires_at.isoformat(),
        "expires_in_days": _remaining_days(invite.expires_at, now),
        "job_title": job.title,
        "version": job.version,
        "reused": reused,
    }


@router.get("/jobs/{job_id}/application-link", response_model=ApplicationLinkStatus)
def get_application_link(
    job_id: int,
    user: User = Depends(require_roles("recruiter", "hr_operations", "system_admin")),
    db: Session = Depends(get_db),
):
    """Return an existing usable link without creating or changing its expiry."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    if job.status == "closed":
        raise _err(409, "job_closed", "Reopen the job before sharing an application link.")
    if job.approval_status != "approved":
        raise _err(409, "criteria_not_approved",
                   "Only jobs with approved criteria can accept candidate applications.")

    now = datetime.now(timezone.utc)
    invite = (
        db.query(JobApplicationInvite)
        .filter(
            JobApplicationInvite.job_id == job.id,
            JobApplicationInvite.status == "active",
            JobApplicationInvite.expires_at > now,
            JobApplicationInvite.token_value != "",
        )
        .order_by(JobApplicationInvite.created_at.desc())
        .first()
    )
    if not invite:
        return {"active": False}
    return {"active": True, **_link_payload(job, invite, reused=True)}


@router.post("/jobs/{job_id}/application-link", response_model=ApplicationLinkOut)
def create_application_link(
    job_id: int,
    payload: ApplicationLinkIn | None = None,
    user: User = Depends(require_roles("recruiter", "hr_operations", "system_admin")),
    db: Session = Depends(get_db),
):
    """Return the job's current link, creating one only when none is active.

    Clicking the button repeatedly must not rotate the URL candidates already have. The expiry can
    be changed in place with PATCH and the link can be revoked with DELETE.
    """
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    if job.status == "closed":
        raise _err(409, "job_closed", "Reopen the job before sharing an application link.")
    if job.approval_status != "approved":
        raise _err(409, "criteria_not_approved",
                   "Only jobs with approved criteria can accept candidate applications.")

    days = payload.expires_in_days if payload else 7
    now = datetime.now(timezone.utc)
    reusable: JobApplicationInvite | None = None
    for old in _active_invites(db, job.id):
        if _aware(old.expires_at) <= now:
            old.status = "expired"
        elif old.token_value and reusable is None:
            reusable = old
        else:
            # Legacy rows have no recoverable raw token, and duplicate active rows must not remain.
            old.status = "revoked"

    if reusable:
        db.commit()
        return _link_payload(job, reusable, reused=True)

    raw = secrets.token_urlsafe(32)
    invite = JobApplicationInvite(
        job_id=job.id,
        token_hash=_hash_token(raw),
        token_value=raw,
        expires_at=now + timedelta(days=days),
        created_by=user.id,
    )
    db.add(invite)
    audit.record(
        db, user=user, action="job.application_link_created", entity_type="job",
        entity_id=job.id, detail={"expires_at": invite.expires_at.isoformat()},
    )
    db.commit()
    return _link_payload(job, invite, reused=False)


@router.patch("/jobs/{job_id}/application-link")
def update_application_link_expiry(
    job_id: int,
    payload: ApplicationLinkIn,
    user: User = Depends(require_roles("recruiter", "hr_operations", "system_admin")),
    db: Session = Depends(get_db),
):
    """Change the expiry of the active link in place without changing the shared URL."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    invite = (
        db.query(JobApplicationInvite)
        .filter(JobApplicationInvite.job_id == job.id,
                JobApplicationInvite.status == "active")
        .order_by(JobApplicationInvite.created_at.desc())
        .first()
    )
    if not invite:
        raise _err(404, "application_link_not_found",
                   "Create an application link before changing its expiry.")
    invite.expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)
    audit.record(
        db, user=user, action="job.application_link_expiry_updated", entity_type="job",
        entity_id=job.id, detail={"expires_at": invite.expires_at.isoformat(),
                                  "expires_in_days": payload.expires_in_days},
    )
    db.commit()
    return {
        "expires_at": invite.expires_at.isoformat(),
        "expires_in_days": payload.expires_in_days,
    }


@router.delete("/jobs/{job_id}/application-link")
def close_application_link(
    job_id: int,
    user: User = Depends(require_roles("recruiter", "hr_operations", "system_admin")),
    db: Session = Depends(get_db),
):
    """Revoke the active link immediately. The shared URL stops working for candidates."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    invites = _active_invites(db, job.id)
    for invite in invites:
        invite.status = "revoked"
    if invites:
        audit.record(
            db, user=user, action="job.application_link_closed", entity_type="job",
            entity_id=job.id, detail={"revoked": len(invites)},
        )
    db.commit()
    return {"status": "closed"}


@router.get("/apply/{token}")
def get_application_form(token: str, db: Session = Depends(get_db)):
    invite = _invite(db, token)
    job = _invite_job(db, invite)
    invite.last_opened_at = datetime.now(timezone.utc)
    db.commit()
    return {
        "company_name": settings.company_name,
        "job": {
            "id": job.id,
            "title": job.title,
            "description": job.description,
            "responsibilities": job.responsibilities,
            "required_skills": job.required_skills,
            "preferred_skills": job.preferred_skills,
            "experience_requirements": job.experience_requirements,
            "certifications": job.certifications,
            "version": job.version,
        },
        "consent": {
            "text": CONSENT_TEXT,
            "policy_version": CONSENT_POLICY_VERSION,
            "text_hash": CONSENT_TEXT_HASH,
        },
        "expires_at": invite.expires_at.isoformat() if invite.expires_at else None,
    }


@router.post("/apply/{token}")
async def submit_application(
    token: str,
    request: Request,
    name: str = Form(..., min_length=2, max_length=200),
    email: str = Form(..., max_length=200),
    phone: str = Form("", max_length=40),
    note: str = Form("", max_length=2000),
    consent: bool = Form(False),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    invite = _invite(db, token)
    job = _invite_job(db, invite)
    if not consent:
        raise _err(422, "consent_required",
                   "Please read and accept the consent statement before submitting.")
    # Older hard-deleted applications could leave consent rows behind. SQLite may reuse
    # their HRCase IDs, so remove only consent records that no longer belong to an application.
    db.query(CandidateConsent).filter(
        CandidateConsent.hr_case_id.not_in(db.query(HRCase.id))
    ).delete(synchronize_session=False)
    clean_name = name.strip()
    clean_email = email.strip().lower()
    if not _EMAIL.fullmatch(clean_email):
        raise _err(422, "invalid_email", "Enter a valid email address.")
    clean_phone = phone.strip()
    if clean_phone and not _PHONE.fullmatch(clean_phone):
        raise _err(422, "invalid_phone", "Enter a valid phone number or leave it blank.")

    filename = os.path.basename(file.filename or "")
    if not filename.lower().endswith(".pdf"):
        raise _err(400, "unsupported_format", "Only PDF resumes are supported.")
    data = await file.read(settings.max_upload_bytes + 1)
    if not data:
        raise _err(400, "empty_file", "The uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise _err(413, "file_too_large", f"File exceeds {settings.max_upload_mb} MB.")

    same_email = (
        db.query(HRCase)
        .filter(HRCase.job_id == job.id, HRCase.applicant_email == clean_email)
        .first()
    )
    if same_email:
        raise _err(409, "duplicate_application",
                   "An application with this email already exists for this job.")

    digest = hashlib.sha256(data).hexdigest()
    existing_resume = db.query(Resume).filter(Resume.sha256 == digest).first()
    if existing_resume:
        duplicate_case = (
            db.query(HRCase)
            .filter(HRCase.job_id == job.id, HRCase.resume_id == existing_resume.id)
            .first()
        )
        if duplicate_case:
            raise _err(409, "duplicate_application",
                       "An application with this resume already exists for this job.")
        resume = existing_resume
        candidate = resume.candidate
        if candidate and (not candidate.display_name or candidate.display_name == "Candidate"):
            candidate.display_name = clean_name[:200]
    else:
        try:
            parsed = parse_pdf(data)
        except ResumeParseError as exc:
            raise _err(422, exc.code, exc.message)
        flags = detect_prompt_injection(parsed.full_text)
        stored_path = settings.upload_dir / f"{uuid.uuid4().hex}.pdf"
        stored_path.write_bytes(data)
        candidate = Candidate(display_name=clean_name[:200])
        resume = Resume(
            candidate=candidate,
            original_filename=filename[:255],
            stored_path=str(stored_path),
            sha256=digest,
            page_count=parsed.page_count,
            extracted_text=parsed.full_text,
            pages=parsed.pages,
            sections=parsed.sections,
            injection_flags=flags,
            parse_status="flagged" if flags else "parsed",
            source="candidate_upload",
        )
        db.add(resume)
        db.flush()

    case = HRCase(
        job_id=job.id,
        resume_id=resume.id,
        application_status="applied",
        applicant_name=clean_name[:200],
        applicant_email=clean_email,
        applicant_phone=clean_phone,
        applicant_note=note.strip(),
        application_source="job_link",
    )
    db.add(case)
    db.flush()
    now = datetime.now(timezone.utc)
    db.add(CandidateConsent(
        hr_case_id=case.id,
        purpose=CONSENT_PURPOSE,
        policy_version=CONSENT_POLICY_VERSION,
        text_hash=CONSENT_TEXT_HASH,
        granted_at=now,
        ip_address=(request.client.host if request.client else "")[:64],
        user_agent=(request.headers.get("user-agent") or "")[:300],
    ))
    audit.record(
        db, user=None, actor_role="candidate", action="candidate.application_submitted",
        entity_type="hr_case", entity_id=case.id,
        detail={"job_id": job.id, "resume_id": resume.id, "email": clean_email,
                "source": "job_link"},
    )
    db.commit()
    return {
        "status": "submitted",
        "application_id": case.id,
        "candidate_label": clean_name,
        "job_title": job.title,
        "message": "Your application has been submitted to the recruiting team.",
    }
