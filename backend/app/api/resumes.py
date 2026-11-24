import hashlib
import os
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user, require_roles
from app.database.connection import get_db
from app.database.models import Candidate, Resume, User
from app.responsible_ai.content_safety import detect_prompt_injection
from app.services import audit
from app.services.pdf_parser import ResumeParseError, parse_pdf

router = APIRouter(prefix="/resumes", tags=["resumes"])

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
    model_config = ConfigDict(from_attributes=True)
    id: int
    candidate_id: int
    original_filename: str
    page_count: int
    parse_status: str
    injection_flags: list[str]
    sections: list[SectionOut]
    created_at: datetime


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


@router.post("/upload", response_model=ResumeOut, status_code=201)
async def upload_resume(
    file: UploadFile = File(...),
    candidate_label: str = Form("Synthetic Candidate"),
    user: User = Depends(require_roles("recruiter")),
    db: Session = Depends(get_db),
):
    filename = os.path.basename(file.filename or "")
    if not filename.lower().endswith(".pdf"):
        raise _error(400, "unsupported_format", "Only .pdf files are supported in the MVP.")

    data = await file.read(settings.max_upload_bytes + 1)
    if not data:
        raise _error(400, "empty_file", "The uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise _error(413, "file_too_large", f"File exceeds {settings.max_upload_mb} MB.")

    try:
        parsed = parse_pdf(data)
    except ResumeParseError as e:
        raise _error(ERROR_STATUS.get(e.code, 422), e.code, e.message)

    # Resume text is untrusted: flag suspicious instructions, do not obey or silently drop.
    flags = detect_prompt_injection(parsed.full_text)

    stored_path = settings.upload_dir / f"{uuid.uuid4().hex}.pdf"  # never use the user's filename on disk
    stored_path.write_bytes(data)

    candidate = Candidate(display_name=candidate_label.strip()[:200] or "Synthetic Candidate")
    resume = Resume(
        candidate=candidate,
        original_filename=filename[:255],
        stored_path=str(stored_path),
        sha256=hashlib.sha256(data).hexdigest(),
        page_count=parsed.page_count,
        extracted_text=parsed.full_text,
        pages=parsed.pages,
        sections=parsed.sections,
        injection_flags=flags,
        parse_status="flagged" if flags else "parsed",
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)
    audit.record(db, user=user, action="resume.upload", entity_type="resume", entity_id=resume.id,
                 detail={"page_count": resume.page_count, "injection_flags": len(flags)})
    db.commit()
    return resume


@router.get("/{resume_id}", response_model=ResumeOut)
def get_resume(resume_id: int, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    resume = db.get(Resume, resume_id)
    if not resume:
        raise _error(404, "resume_not_found", "Resume not found.")
    return resume
