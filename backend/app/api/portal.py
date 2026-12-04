"""Candidate-facing magic-link portal and recruiter-side invite management.

The portal is intentionally unauthenticated: the unguessable, expiring token in the URL is the
credential. It exposes only candidate-safe information (job details, approved requirements, their
own resume, consent and their own requests) and never internal AI evidence, confidence or notes.
"""
import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import require_roles
from app.database.connection import get_db
from app.database.models import (Candidate, CandidateConsent, CandidateInvite,
                                 CandidateRequest, HRCase, Job, Resume, ScreeningRun, User)
from app.responsible_ai.content_safety import detect_prompt_injection
from app.services import audit
from app.services.candidate_consent import (CONSENT_POLICY_VERSION, CONSENT_PURPOSE,
                                           CONSENT_TEXT, CONSENT_TEXT_HASH)
from app.services.communication import extract_email
from app.services.pdf_parser import ResumeParseError, parse_pdf

router = APIRouter(tags=["candidate-portal"])

STATUS_LABELS = {
    "applied": "Application received",
    "screening": "Application under review",
    "shortlisted": "Shortlisted for the next round",
    "interview": "Interview stage",
    "selected": "Selected",
    "on_hold": "On hold",
    "rejected": "Not progressing",
    "onboarding": "Onboarding",
}


class ConsentIn(BaseModel):
    accepted: bool
    policy_version: str | None = Field(default=None, max_length=40)


class RequestIn(BaseModel):
    kind: Literal["correction", "review"]
    message: str = Field(min_length=5, max_length=2000)


class ResolveRequestIn(BaseModel):
    note: str = Field(default="", max_length=1000)


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _invite(db: Session, token: str) -> CandidateInvite:
    invite = (
        db.query(CandidateInvite)
        .filter(CandidateInvite.token_hash == _hash_token(token))
        .first()
    )
    if not invite or invite.status != "active":
        raise _err(404, "invite_not_found", "This candidate link is invalid or has been revoked.")
    if _aware(invite.expires_at) and _aware(invite.expires_at) < datetime.now(timezone.utc):
        invite.status = "expired"
        db.commit()
        raise _err(410, "invite_expired", "This candidate link has expired. Ask the recruiter for a new one.")
    return invite


def _context(db: Session, invite: CandidateInvite) -> tuple[HRCase, Job, Resume]:
    case = db.get(HRCase, invite.hr_case_id)
    if not case:
        raise _err(404, "application_not_found", "The application for this link no longer exists.")
    job = db.get(Job, case.job_id)
    resume = db.get(Resume, case.resume_id)
    if not job or not resume:
        raise _err(404, "application_not_found", "The application for this link is incomplete.")
    return case, job, resume


def _consent_payload(consent: CandidateConsent | None) -> dict:
    granted = bool(consent and consent.granted_at and not consent.withdrawn_at)
    return {
        "required": True,
        "purpose": CONSENT_PURPOSE,
        "policy_version": CONSENT_POLICY_VERSION,
        "text": CONSENT_TEXT,
        "text_hash": CONSENT_TEXT_HASH,
        "status": "granted" if granted else ("withdrawn" if consent and consent.withdrawn_at else "pending"),
        "granted_at": consent.granted_at.isoformat() if consent and consent.granted_at else None,
        "withdrawn_at": consent.withdrawn_at.isoformat() if consent and consent.withdrawn_at else None,
    }


def _request_rows(db: Session, case_id: int) -> list[dict]:
    rows = (
        db.query(CandidateRequest)
        .filter(CandidateRequest.hr_case_id == case_id)
        .order_by(CandidateRequest.created_at.desc())
        .all()
    )
    return [
        {
            "id": row.id,
            "kind": row.kind,
            "message": row.message,
            "status": row.status,
            "resolution_note": row.resolution_note,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
        }
        for row in rows
    ]


def _resume_payload(resume: Resume, *, can_replace: bool) -> dict:
    return {
        "id": resume.id,
        "filename": resume.original_filename,
        "page_count": resume.page_count,
        "source": resume.source,
        "uploaded_at": resume.created_at.isoformat() if resume.created_at else None,
        "can_replace": can_replace,
    }


def _criterion_rows(job: Job) -> list[dict]:
    return [
        {
            "name": criterion.name,
            "type": criterion.type,
            "description": criterion.description,
        }
        for criterion in job.criteria
    ]


@router.get("/portal/{token}")
def get_portal(token: str, request: Request, db: Session = Depends(get_db)):
    """Public candidate view. No FairHire login is required."""
    invite = _invite(db, token)
    case, job, resume = _context(db, invite)
    invite.last_opened_at = datetime.now(timezone.utc)
    db.commit()

    consent = (
        db.query(CandidateConsent)
        .filter(
            CandidateConsent.hr_case_id == case.id,
            CandidateConsent.purpose == CONSENT_PURPOSE,
        )
        .first()
    )
    can_replace = case.screening_run_id is None
    return {
        "candidate_label": resume.candidate.display_name if resume.candidate else "Candidate",
        "candidate_email": extract_email(resume.extracted_text),
        "job": {
            "title": job.title,
            "description": job.description,
            "responsibilities": job.responsibilities,
            "required_skills": job.required_skills,
            "preferred_skills": job.preferred_skills,
            "experience_requirements": job.experience_requirements,
            "certifications": job.certifications,
            "version": job.version,
            "status": job.status,
        },
        "criteria": _criterion_rows(job),
        "resume": _resume_payload(resume, can_replace=can_replace),
        "consent": _consent_payload(consent),
        "requests": _request_rows(db, case.id),
        "application_status": case.application_status,
        "application_status_label": STATUS_LABELS.get(
            case.application_status, "Application received"
        ),
        "expires_at": invite.expires_at.isoformat() if invite.expires_at else None,
        "demo_note": (
            "This is the candidate-facing view. In a real deployment the candidate receives this "
            "private link by email; no FairHire staff login is used here."
        ),
    }


@router.get("/portal/{token}/resume")
def download_portal_resume(token: str, db: Session = Depends(get_db)):
    invite = _invite(db, token)
    _, _, resume = _context(db, invite)
    path = Path(resume.stored_path)
    if not path.is_file():
        raise _err(404, "resume_file_missing", "The stored PDF is no longer available.")
    return FileResponse(path, media_type="application/pdf", filename=resume.original_filename)


@router.post("/portal/{token}/consent")
def set_consent(token: str, payload: ConsentIn, request: Request, db: Session = Depends(get_db)):
    invite = _invite(db, token)
    case, _, _ = _context(db, invite)
    if payload.policy_version and payload.policy_version != CONSENT_POLICY_VERSION:
        raise _err(409, "consent_version_changed", "The consent text has changed. Reload the page.")
    consent = (
        db.query(CandidateConsent)
        .filter(
            CandidateConsent.hr_case_id == case.id,
            CandidateConsent.purpose == CONSENT_PURPOSE,
        )
        .first()
    )
    now = datetime.now(timezone.utc)
    if not consent:
        consent = CandidateConsent(
            hr_case_id=case.id,
            purpose=CONSENT_PURPOSE,
            policy_version=CONSENT_POLICY_VERSION,
            text_hash=CONSENT_TEXT_HASH,
            granted_at=now,
        )
        db.add(consent)
    if payload.accepted:
        consent.policy_version = CONSENT_POLICY_VERSION
        consent.text_hash = CONSENT_TEXT_HASH
        consent.granted_at = now
        consent.withdrawn_at = None
        action = "candidate.consent_granted"
    else:
        consent.withdrawn_at = now
        action = "candidate.consent_withdrawn"
    consent.ip_address = (request.client.host if request.client else "")[:64]
    consent.user_agent = (request.headers.get("user-agent") or "")[:300]
    audit.record(
        db, user=None, actor_role="candidate", action=action,
        entity_type="hr_case", entity_id=case.id,
        correlation_id=case.screening_run.correlation_id if case.screening_run else "",
        detail={"policy_version": CONSENT_POLICY_VERSION, "text_hash": CONSENT_TEXT_HASH},
    )
    db.commit()
    return _consent_payload(consent)


@router.post("/portal/{token}/resume")
async def replace_portal_resume(
    token: str, file: UploadFile = File(...), db: Session = Depends(get_db)
):
    """Candidate can replace the resume only before screening has started."""
    invite = _invite(db, token)
    case, job, current = _context(db, invite)
    if case.screening_run_id is not None:
        raise _err(
            409, "screening_already_started",
            "Screening has already started. Please send a correction request instead.",
        )
    filename = os.path.basename(file.filename or "")
    if not filename.lower().endswith(".pdf"):
        raise _err(400, "unsupported_format", "Only PDF resumes are supported.")
    data = await file.read(settings.max_upload_bytes + 1)
    if not data:
        raise _err(400, "empty_file", "The uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise _err(413, "file_too_large", f"File exceeds {settings.max_upload_mb} MB.")
    digest = hashlib.sha256(data).hexdigest()
    duplicate = db.query(Resume).filter(Resume.sha256 == digest).first()
    if duplicate:
        if duplicate.id == current.id:
            return _resume_payload(current, can_replace=True)
        raise _err(409, "duplicate_resume", "This resume has already been uploaded.")
    try:
        parsed = parse_pdf(data)
    except ResumeParseError as exc:
        raise _err(422, exc.code, exc.message)

    flags = detect_prompt_injection(parsed.full_text)
    stored_path = settings.upload_dir / f"{uuid.uuid4().hex}.pdf"
    stored_path.write_bytes(data)
    candidate = current.candidate or Candidate(
        display_name=(current.candidate.display_name if current.candidate else "Candidate")
    )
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
    case.resume_id = resume.id
    audit.record(
        db, user=None, actor_role="candidate", action="candidate.resume_replaced",
        entity_type="hr_case", entity_id=case.id,
        detail={
            "filename": filename,
            "previous_resume_id": current.id,
            "resume_id": resume.id,
            "job_id": job.id,
            "injection_flags": len(flags),
        },
    )
    db.commit()
    db.refresh(resume)
    return _resume_payload(resume, can_replace=True)


@router.post("/portal/{token}/requests")
def create_candidate_request(token: str, payload: RequestIn, db: Session = Depends(get_db)):
    invite = _invite(db, token)
    case, _, _ = _context(db, invite)
    open_same_kind = (
        db.query(CandidateRequest)
        .filter(
            CandidateRequest.hr_case_id == case.id,
            CandidateRequest.kind == payload.kind,
            CandidateRequest.status == "open",
        )
        .first()
    )
    if open_same_kind:
        open_same_kind.message = payload.message.strip()
        request_row = open_same_kind
    else:
        request_row = CandidateRequest(
            hr_case_id=case.id, kind=payload.kind, message=payload.message.strip()
        )
        db.add(request_row)
        db.flush()
    audit.record(
        db, user=None, actor_role="candidate", action=f"candidate.{payload.kind}_requested",
        entity_type="hr_case", entity_id=case.id,
        detail={"request_id": request_row.id, "kind": payload.kind},
    )
    db.commit()
    return _request_rows(db, case.id)


# ---------------------------------------------------------------------------
# Recruiter / HR Operations side
# ---------------------------------------------------------------------------

@router.post("/hr/cases/{case_id}/invite")
def create_candidate_invite(
    case_id: int,
    user: User = Depends(require_roles("recruiter", "hr_operations", "system_admin")),
    db: Session = Depends(get_db),
):
    case = db.get(HRCase, case_id)
    if not case:
        raise _err(404, "case_not_found", "Application not found.")
    now = datetime.now(timezone.utc)
    # Only one active link per application; creating a new one revokes older links.
    for old in (
        db.query(CandidateInvite)
        .filter(CandidateInvite.hr_case_id == case.id, CandidateInvite.status == "active")
        .all()
    ):
        old.status = "revoked"
    raw = secrets.token_urlsafe(32)
    invite = CandidateInvite(
        hr_case_id=case.id,
        token_hash=_hash_token(raw),
        expires_at=now + timedelta(hours=settings.candidate_invite_ttl_hours),
        created_by=user.id,
    )
    db.add(invite)
    audit.record(
        db, user=user, action="candidate.invite_created", entity_type="hr_case",
        entity_id=case.id, detail={"expires_at": invite.expires_at.isoformat()},
    )
    db.commit()
    resume = db.get(Resume, case.resume_id)
    return {
        "url": f"{settings.frontend_base_url}/portal/{raw}",
        "expires_at": invite.expires_at.isoformat(),
        "candidate_label": resume.candidate.display_name if resume and resume.candidate else "Candidate",
        "job_title": (db.get(Job, case.job_id).title if db.get(Job, case.job_id) else ""),
    }


@router.get("/hr/cases/{case_id}/portal")
def get_case_portal_status(
    case_id: int,
    user: User = Depends(require_roles("recruiter", "hr_operations", "system_admin")),
    db: Session = Depends(get_db),
):
    case = db.get(HRCase, case_id)
    if not case:
        raise _err(404, "case_not_found", "Application not found.")
    consent = (
        db.query(CandidateConsent)
        .filter(
            CandidateConsent.hr_case_id == case.id,
            CandidateConsent.purpose == CONSENT_PURPOSE,
        )
        .first()
    )
    invite = (
        db.query(CandidateInvite)
        .filter(CandidateInvite.hr_case_id == case.id)
        .order_by(CandidateInvite.created_at.desc())
        .first()
    )
    return {
        "case_id": case.id,
        "consent": _consent_payload(consent),
        "invite": {
            "status": invite.status if invite else "not_created",
            "expires_at": invite.expires_at.isoformat() if invite else None,
            "last_opened_at": (
                invite.last_opened_at.isoformat()
                if invite and invite.last_opened_at else None
            ),
        } if invite else None,
        "requests": _request_rows(db, case.id),
        "open_request_count": sum(1 for row in _request_rows(db, case.id) if row["status"] == "open"),
    }


@router.get("/hr/candidate-requests")
def list_candidate_requests(
    status: str = "open",
    user: User = Depends(require_roles("recruiter", "hr_operations", "system_admin")),
    db: Session = Depends(get_db),
):
    query = db.query(CandidateRequest)
    if status and status != "all":
        query = query.filter(CandidateRequest.status == status)
    rows = query.order_by(CandidateRequest.created_at.desc()).all()
    result = []
    for row in rows:
        case = db.get(HRCase, row.hr_case_id)
        resume = db.get(Resume, case.resume_id) if case else None
        job = db.get(Job, case.job_id) if case else None
        result.append({
            "id": row.id,
            "case_id": row.hr_case_id,
            "kind": row.kind,
            "message": row.message,
            "status": row.status,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "candidate_label": (
                resume.candidate.display_name if resume and resume.candidate else "Candidate"
            ),
            "job_title": job.title if job else "",
        })
    return result


@router.post("/hr/candidate-requests/{request_id}/resolve")
def resolve_candidate_request(
    request_id: int,
    payload: ResolveRequestIn,
    user: User = Depends(require_roles("recruiter", "hr_operations", "system_admin")),
    db: Session = Depends(get_db),
):
    row = db.get(CandidateRequest, request_id)
    if not row:
        raise _err(404, "request_not_found", "Candidate request not found.")
    row.status = "resolved"
    row.resolution_note = payload.note.strip()
    row.resolved_by = user.id
    row.resolved_at = datetime.now(timezone.utc)
    audit.record(
        db, user=user, action="candidate.request_resolved", entity_type="hr_case",
        entity_id=row.hr_case_id, detail={"request_id": row.id, "kind": row.kind},
    )
    db.commit()
    return {"id": row.id, "status": row.status, "resolved_at": row.resolved_at.isoformat()}
