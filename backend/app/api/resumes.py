import hashlib
import logging
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user
from app.database.connection import get_db
from app.database.models import (Candidate, CandidateConsent, CandidateInvite,
                                 CandidateRequest, HRCase, Job, Resume, User)
from app.responsible_ai.content_safety import detect_prompt_injection
from app.services import audit
from app.services.links import extract_links
from app.services.pdf_parser import ResumeParseError, parse_pdf

router = APIRouter(prefix="/resumes", tags=["resumes"])
logger = logging.getLogger(__name__)

ERROR_STATUS = {
    "not_pdf": 400,
    "too_many_pages": 422,
    "no_text": 422,
    "encrypted": 422,
    "unreadable": 422,
}


class SectionOut(BaseModel):
    name: str
    pages: list[int]
    text: str


class ResumeOut(BaseModel):
    id: int
    candidate_id: int
    candidate_label: str
    original_filename: str
    page_count: int
    parse_status: str
    injection_flags: list[str]
    sections: list[SectionOut]
    links: list[dict]
    created_at: datetime


class BatchFailure(BaseModel):
    filename: str
    code: str
    message: str


class BatchOut(BaseModel):
    uploaded: list[ResumeOut]
    failed: list[BatchFailure]
    total: int


class LinkIn(BaseModel):
    type: str = Field(pattern="^(github|linkedin|leetcode|portfolio)$")
    url: str = Field(min_length=8, max_length=500)


class LinksIn(BaseModel):
    links: list[LinkIn] = Field(max_length=6)


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


_NAME_RE = re.compile(r"^[A-Z][a-zA-Z'.-]+(?:\s+[A-Z][a-zA-Z'.-]+){1,3}$")
_CONTACT_HINTS = re.compile(r"@|http|www|linkedin|github|leetcode|phone|email|mob|contact|address|location|india|\+?\d{3}", re.I)
_RESUME_HEADINGS = {
    "about me", "achievements", "academic projects", "awards", "career objective", "certificates",
    "certifications", "contact", "contact details", "core skills", "education", "experience",
    "internship", "internships", "key skills", "objective", "personal projects", "professional experience",
    "professional summary", "profile", "projects", "resume", "skills", "summary", "technical skills",
    "work experience",
}


def _label_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    cleaned = re.sub(r"[_\-]+", " ", stem).strip()
    cleaned = re.sub(r"(?i)\b(resume|cv)\b", "", cleaned).strip()
    return (cleaned.title() or "Candidate")[:200]


def _infer_candidate_name(text: str | None, filename: str) -> str:
    """Best-effort name from resume text; falls back to filename. Never guesses beyond text."""
    if text:
        for raw in text.splitlines()[:12]:
            line = re.sub(r"\s+", " ", raw).strip(" -|•\t")
            if not line or len(line) < 4 or len(line) > 60:
                continue
            if _CONTACT_HINTS.search(line):
                continue
            normalized = re.sub(r"[^a-z ]+", "", line.lower()).strip()
            if normalized in _RESUME_HEADINGS:
                continue
            if _NAME_RE.match(line):
                # Avoid section headings while still accepting a genuine all-caps name.
                if line.upper() == line and len(line.split()) > 3:
                    continue
                return line[:200]
    return _label_from_filename(filename)


def _payload(resume: Resume) -> dict:
    links = extract_links(resume.extracted_text)
    seen = {link["url"].lower().rstrip("/") for link in links}
    for link in (resume.extra_links or []):
        key = str(link.get("url", "")).lower().rstrip("/")
        if key and key not in seen:
            links.append(link)
            seen.add(key)
    return {
        "id": resume.id,
        "candidate_id": resume.candidate_id,
        "candidate_label": resume.candidate.display_name if resume.candidate else "Candidate",
        "original_filename": resume.original_filename,
        "page_count": resume.page_count,
        "parse_status": resume.parse_status,
        "injection_flags": resume.injection_flags or [],
        "sections": resume.sections or [],
        "links": links,
        "created_at": resume.created_at,
    }


async def _read_and_store(
    db: Session, user: User, file: UploadFile, candidate_label: str | None, job: Job | None
) -> Resume:
    filename = os.path.basename(file.filename or "")
    if not filename.lower().endswith(".pdf"):
        raise _error(400, "unsupported_format", "Only .pdf files are supported in the MVP.")

    data = await file.read(settings.max_upload_bytes + 1)
    if not data:
        raise _error(400, "empty_file", "The uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise _error(413, "file_too_large", f"File exceeds {settings.max_upload_mb} MB.")
    file_sha256 = hashlib.sha256(data).hexdigest()
    existing = db.query(Resume).filter(Resume.sha256 == file_sha256).first()
    if existing:
        # One physical resume may legitimately apply to several jobs. Reuse the stored file and
        # candidate, but never create the same application twice for the same job.
        if job is not None:
            already_applied = (
                db.query(HRCase)
                .filter(HRCase.job_id == job.id, HRCase.resume_id == existing.id)
                .first()
            )
            if already_applied:
                raise _error(
                    409,
                    "duplicate_application",
                    "This candidate is already in this job's pipeline.",
                )
            db.add(HRCase(job_id=job.id, resume_id=existing.id, application_status="applied"))
            audit.record(
                db,
                user=user,
                action="resume.reused_for_job",
                entity_type="resume",
                entity_id=existing.id,
                detail={"job_id": job.id, "filename": filename},
            )
            db.commit()
            db.refresh(existing)
            return existing
        raise _error(
            409,
            "duplicate_resume",
            "This resume already exists in the candidate library. Select a job to add it to "
            "another application.",
        )

    try:
        parsed = parse_pdf(data)
    except ResumeParseError as e:
        raise _error(ERROR_STATUS.get(e.code, 422), e.code, e.message)

    # Resume text is untrusted: flag suspicious instructions, do not obey or silently drop.
    flags = detect_prompt_injection(parsed.full_text)

    stored_path = settings.upload_dir / f"{uuid.uuid4().hex}.pdf"  # never use the user's filename on disk
    stored_path.write_bytes(data)

    supplied = (candidate_label or "").strip()
    label = supplied or _infer_candidate_name(parsed.full_text, filename)
    candidate = Candidate(display_name=label[:200])
    resume = Resume(
        candidate=candidate,
        original_filename=filename[:255],
        stored_path=str(stored_path),
        sha256=file_sha256,
        page_count=parsed.page_count,
        extracted_text=parsed.full_text,
        pages=parsed.pages,
        sections=parsed.sections,
        injection_flags=flags,
        parse_status="flagged" if flags else "parsed",
    )
    db.add(resume)
    db.flush()
    if job:
        db.add(HRCase(job_id=job.id, resume_id=resume.id, application_status="applied"))
    db.commit()
    db.refresh(resume)
    audit.record(db, user=user, action="resume.upload", entity_type="resume", entity_id=resume.id,
                 detail={"page_count": resume.page_count, "injection_flags": len(flags),
                         "filename": filename, "job_id": job.id if job else None})
    db.commit()
    return resume


def _approved_job(db: Session, job_id: int | None) -> Job | None:
    if job_id is None:
        return None
    job = db.get(Job, job_id)
    if not job:
        raise _error(404, "job_not_found", "Job not found.")
    if job.status == "closed":
        raise _error(409, "job_closed",
                     "This job is closed. Reopen it before adding new candidates.")
    if job.approval_status != "approved":
        raise _error(409, "criteria_not_approved",
                     "An application can only be created for a job with approved criteria.")
    return job


@router.post("/upload", response_model=ResumeOut, status_code=201)
async def upload_resume(
    file: UploadFile = File(...),
    candidate_label: str = Form(""),
    job_id: int | None = Form(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _approved_job(db, job_id)
    resume = await _read_and_store(db, user, file, candidate_label, job)
    return _payload(resume)


@router.post("/upload-batch", response_model=BatchOut, status_code=201)
async def upload_resumes_batch(
    files: list[UploadFile] = File(...),
    candidate_label: str = Form(""),
    job_id: int | None = Form(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload several resumes in one go. One bad file never discards the successful ones."""
    job = _approved_job(db, job_id)
    uploaded: list[dict] = []
    failed: list[dict] = []
    for file in files:
        try:
            resume = await _read_and_store(db, user, file, candidate_label or None, job)
            uploaded.append(_payload(resume))
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            failed.append({
                "filename": os.path.basename(file.filename or "unknown"),
                "code": detail.get("code", "upload_failed"),
                "message": detail.get("message", "Upload failed."),
            })
        except Exception:
            db.rollback()
            logger.exception("Resume batch upload failed")
            failed.append({
                "filename": os.path.basename(file.filename or "unknown"),
                "code": "upload_failed",
                "message": "The file could not be processed.",
            })
    return {"uploaded": uploaded, "failed": failed, "total": len(files)}


@router.get("/pending-screening")
def pending_screening_applications(
    job_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not db.get(Job, job_id):
        raise _error(404, "job_not_found", "Job not found.")
    cases = (
        db.query(HRCase)
        .filter(
            HRCase.job_id == job_id,
            HRCase.screening_run_id.is_(None),
            HRCase.screening_excluded.is_(False),
        )
        .order_by(HRCase.id)
        .all()
    )
    pending = []
    for case in cases:
        resume = db.get(Resume, case.resume_id)
        if not resume:
            continue
        consent = (
            db.query(CandidateConsent)
            .filter(
                CandidateConsent.hr_case_id == case.id,
                CandidateConsent.purpose == "recruitment_screening",
            )
            .first()
        )
        consent_given = bool(consent and consent.granted_at and not consent.withdrawn_at)
        invite = (
            db.query(CandidateInvite)
            .filter(CandidateInvite.hr_case_id == case.id)
            .order_by(CandidateInvite.created_at.desc())
            .first()
        )
        open_requests = (
            db.query(CandidateRequest)
            .filter(
                CandidateRequest.hr_case_id == case.id,
                CandidateRequest.status == "open",
            )
            .order_by(CandidateRequest.created_at)
            .all()
        )
        pending.append({
            "application_id": case.id,
            "resume_id": resume.id,
            "candidate_label": (
                case.applicant_name
                if case.application_source == "job_link" and case.applicant_name
                else (resume.candidate.display_name if resume.candidate else "Candidate")
            ),
            "original_filename": resume.original_filename,
            "page_count": resume.page_count,
            "parse_status": resume.parse_status,
            "injection_flags": resume.injection_flags or [],
            "resume_source": resume.source,
            "application_source": case.application_source,
            "applicant_email": case.applicant_email,
            "applicant_phone": case.applicant_phone,
            "applicant_note": case.applicant_note,
            "consent_given": consent_given,
            "consent_status": (
                "granted" if consent_given
                else ("withdrawn" if consent and consent.withdrawn_at else "pending")
            ),
            "invite_status": invite.status if invite else "not_created",
            "open_request_count": len(open_requests),
            "open_requests": [
                {"id": row.id, "kind": row.kind, "message": row.message}
                for row in open_requests
            ],
        })
    return pending


@router.post("/applications/{application_id}/exclude-from-screening")
def exclude_pending_application(
    application_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = db.get(HRCase, application_id)
    if not case:
        raise _error(404, "application_not_found", "Application not found.")
    if case.screening_run_id is not None:
        raise _error(
            409,
            "screening_already_started",
            "This application already has a screening run and cannot be excluded from the pending batch.",
        )
    if not case.screening_excluded:
        case.screening_excluded = True
        audit.record(
            db,
            user=user,
            action="screening.application_excluded",
            entity_type="application",
            entity_id=case.id,
            detail={"job_id": case.job_id},
        )
        db.commit()
    return {"application_id": case.id, "excluded": True}


@router.get("/{resume_id}", response_model=ResumeOut)
def get_resume(resume_id: int, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    resume = db.get(Resume, resume_id)
    if not resume:
        raise _error(404, "resume_not_found", "Resume not found.")
    return _payload(resume)


@router.get("/{resume_id}/file")
def get_resume_file(resume_id: int, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    """Serve the stored PDF to an authenticated user (used by the embedded viewer)."""
    resume = db.get(Resume, resume_id)
    if not resume:
        raise _error(404, "resume_not_found", "Resume not found.")
    path = Path(resume.stored_path)
    if not path.is_file():
        raise _error(404, "resume_file_missing", "The stored PDF is no longer available.")
    return FileResponse(path, media_type="application/pdf", filename=resume.original_filename)


@router.put("/{resume_id}/links", response_model=ResumeOut)
def set_resume_links(resume_id: int, payload: LinksIn,
                     user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    """Optional recruiter-supplied GitHub / LinkedIn / portfolio links.

    These supplement links found in the resume text; they never influence retrieval or scoring.
    """
    resume = db.get(Resume, resume_id)
    if not resume:
        raise _error(404, "resume_not_found", "Resume not found.")
    cleaned = []
    for link in payload.links:
        url = link.url.strip()
        if not url.lower().startswith(("http://", "https://")):
            raise _error(422, "invalid_link", "Links must start with http:// or https://.")
        cleaned.append({"type": link.type, "url": url,
                        "label": url.split("//", 1)[-1][:80], "supplied_by": "recruiter"})
    resume.extra_links = cleaned
    audit.record(db, user=user, action="resume.links_updated", entity_type="resume",
                 entity_id=resume.id, detail={"links": len(cleaned)})
    db.commit()
    db.refresh(resume)
    return _payload(resume)
