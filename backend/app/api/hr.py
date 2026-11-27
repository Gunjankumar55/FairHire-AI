"""HR operations for interviews, document tracking, offers, and onboarding."""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import require_roles
from app.database.connection import get_db
from app.database.models import (
    Candidate, HRCase, HRDocument, HRInterview, HRLetterTemplate, Job, Resume,
    ScreeningRun, User,
)
from app.services import audit, mail_delivery
from app.services.communication import extract_email

router = APIRouter(prefix="/hr", tags=["hr-operations"])

DEFAULT_TEMPLATES = {
    "offer": {
        "subject": "Offer of employment - {{job_title}}",
        "body": (
            "Dear {{candidate_name}},\n\n"
            "We are pleased to offer you the position of {{job_title}} at {{company_name}}.\n\n"
            "Employment type: {{employment_type}}\n"
            "Work location: {{location}}\n"
            "Compensation: {{compensation}}\n"
            "Proposed joining date: {{start_date}}\n\n"
            "Please reply to this email to confirm whether you accept this offer. "
            "This offer is subject to the terms approved by the hiring team.\n\n"
            "Regards,\n{{company_name}} HR"
        ),
    },
    "joining": {
        "subject": "Joining details - {{job_title}}",
        "body": (
            "Dear {{candidate_name}},\n\n"
            "We look forward to welcoming you to {{company_name}} as {{job_title}}.\n\n"
            "Your joining date is {{joining_date}}. HR will share any remaining joining "
            "instructions through the approved company channel.\n\n"
            "Regards,\n{{company_name}} HR"
        ),
    },
}
TEMPLATE_FIELDS = {
    "offer": {
        "candidate_name", "job_title", "company_name", "employment_type",
        "location", "compensation", "start_date",
    },
    "joining": {"candidate_name", "job_title", "company_name", "joining_date"},
}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PLACEHOLDER = re.compile(r"{{\s*([a-z_]+)\s*}}")
_IST = ZoneInfo("Asia/Kolkata")


class InterviewIn(BaseModel):
    scheduled_at: datetime
    mode: Literal["video", "phone", "in_person"]
    interviewer: str = Field(min_length=2, max_length=160)
    recipient: str | None = Field(default=None, max_length=200)


class DocumentUpdateIn(BaseModel):
    status: Literal["pending", "submitted", "verified", "rejected"]
    required: bool | None = None
    rejection_reason: str = Field(default="", max_length=1000)


class OnboardingUpdateIn(BaseModel):
    offer_response: Literal["pending", "accepted", "declined"] = "pending"
    background_status: Literal["not_started", "pending", "clear", "review", "failed"] = "not_started"
    bank_details_received: bool = False
    joining_date: date | None = None
    joined: bool = False


class OfferTermsIn(BaseModel):
    start_date: date
    employment_type: str = Field(min_length=2, max_length=100)
    location: str = Field(min_length=2, max_length=200)
    compensation: str = Field(min_length=1, max_length=200)


class LetterDraftIn(OfferTermsIn):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=12000)


class JoiningDraftIn(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=12000)


class ApprovalIn(BaseModel):
    decision: Literal["approve", "changes_requested"]
    note: str = Field(default="", max_length=1000)


class TemplateIn(BaseModel):
    subject_template: str = Field(min_length=1, max_length=200)
    body_template: str = Field(min_length=1, max_length=12000)


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _case_or_404(db: Session, case_id: int) -> HRCase:
    case = db.get(HRCase, case_id)
    if not case:
        raise _err(404, "hr_case_not_found", "HR application was not found.")
    return case


def _candidate_details(db: Session, case: HRCase) -> tuple[ScreeningRun | None, Job | None, Resume | None, Candidate | None]:
    run = db.get(ScreeningRun, case.screening_run_id) if case.screening_run_id else None
    resume = db.get(Resume, case.resume_id)
    candidate = db.get(Candidate, resume.candidate_id) if resume else None
    job = db.get(Job, case.job_id)
    return run, job, resume, candidate


def _candidate_email(resume: Resume | None, override: str | None = None) -> str:
    recipient = (override or (extract_email(resume.extracted_text) if resume else "")).strip()
    if not _EMAIL.fullmatch(recipient):
        raise _err(422, "candidate_email_missing",
                   "No valid candidate email is available. Add a valid recipient before sending.")
    return recipient


def _datetime_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=_IST)
    return value.astimezone(timezone.utc)


def _datetime_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _case_payload(db: Session, case: HRCase) -> dict:
    run, job, resume, candidate = _candidate_details(db, case)
    interview = case.interview
    decision = run.decision if run else None
    reviewer = db.get(User, decision.reviewer_id) if decision else None
    return {
        "id": case.id,
        "screening_id": run.id if run else None,
        "candidate_label": candidate.display_name if candidate else "Candidate",
        "candidate_reference": f"CAND-{resume.candidate_id:03d}" if resume else None,
        "candidate_email": extract_email(resume.extracted_text) if resume else "",
        "job_title": job.title if job else "Role",
        "application_status": case.application_status,
        "created_at": _datetime_iso(case.created_at),
        "decision": decision.final_decision if decision else None,
        "decision_details": {
            "type": decision.final_decision,
            "action": decision.action,
            "recorded_by": reviewer.name if reviewer else None,
            "rationale": decision.rationale,
            "recorded_at": _datetime_iso(decision.created_at),
        } if decision else None,
        "interview": {
            "scheduled_at": _datetime_iso(interview.scheduled_at),
            "mode": interview.mode,
            "interviewer": interview.interviewer,
            "recipient": interview.recipient,
            "invitation_sent_at": _datetime_iso(interview.invitation_sent_at),
            "delivery_mode": mail_delivery.DELIVERY_MODE if interview.invitation_sent_at else None,
        } if interview else None,
        "documents": [
            {
                "id": document.id,
                "type": document.document_type,
                "label": document.label,
                "required": document.required,
                "status": document.status,
                "rejection_reason": document.rejection_reason,
                "request_sent_at": _datetime_iso(document.request_sent_at),
                "delivery_mode": mail_delivery.DELIVERY_MODE if document.request_sent_at else None,
            }
            for document in case.documents
        ],
        "offer": {
            "status": case.offer_status,
            "subject": case.offer_subject,
            "body": case.offer_body,
            "start_date": case.offer_start_date.isoformat() if case.offer_start_date else None,
            "compensation": case.offer_compensation,
            "location": case.offer_location,
            "employment_type": case.offer_employment_type,
            "approval_note": case.offer_approval_note,
            "sent_at": _datetime_iso(case.offer_sent_at),
            "delivery_mode": mail_delivery.DELIVERY_MODE if case.offer_sent_at else None,
            "response": case.offer_response,
        },
        "onboarding": {
            "background_status": case.background_status,
            "bank_details_received": case.bank_details_received,
            "joining_date": case.joining_date.isoformat() if case.joining_date else None,
            "joining_letter_status": case.joining_letter_status,
            "joining_subject": case.joining_subject,
            "joining_body": case.joining_body,
            "joining_approval_note": case.joining_approval_note,
            "joining_sent_at": _datetime_iso(case.joining_sent_at),
            "joining_delivery_mode": mail_delivery.DELIVERY_MODE if case.joining_sent_at else None,
        },
    }


def _render_template(kind: str, context: dict, db: Session) -> tuple[str, str]:
    template = db.query(HRLetterTemplate).filter(HRLetterTemplate.kind == kind).first()
    spec = DEFAULT_TEMPLATES[kind]
    subject_template = template.subject_template if template else spec["subject"]
    body_template = template.body_template if template else spec["body"]

    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in TEMPLATE_FIELDS[kind]:
            raise _err(422, "unknown_template_field", f"Template field '{key}' is not supported.")
        return str(context.get(key, ""))

    return _PLACEHOLDER.sub(replace, subject_template), _PLACEHOLDER.sub(replace, body_template)


def _template_fields(kind: str, subject: str, body: str) -> set[str]:
    fields = set(_PLACEHOLDER.findall(subject + body))
    unsupported = fields - TEMPLATE_FIELDS[kind]
    if unsupported:
        raise _err(422, "unknown_template_field",
                   f"Unsupported template field(s): {', '.join(sorted(unsupported))}.")
    return fields


def _deliver(recipient: str, subject: str, body: str) -> None:
    try:
        mail_delivery.simulate_email(recipient, subject, body)
    except ValueError as exc:
        raise _err(422, "invalid_email_header", str(exc))


@router.get("/dashboard")
def hr_dashboard(user: User = Depends(require_roles("hr_operations")),
                 db: Session = Depends(get_db)):
    cases = db.query(HRCase).order_by(HRCase.updated_at.desc(), HRCase.id.desc()).all()
    payloads = [_case_payload(db, case) for case in cases]
    today = datetime.now(_IST).date()
    upcoming_joining = [
        row for row in payloads
        if row["onboarding"]["joining_date"]
        and today.isoformat() <= row["onboarding"]["joining_date"] <=
        (today + timedelta(days=30)).isoformat()
    ]
    return {
        "delivery_mode": mail_delivery.DELIVERY_MODE,
        "counts": {
            "applied_applications": sum(row["application_status"] == "applied" for row in payloads),
            "pending_interviews": sum(
                row["application_status"] == "interview"
                and (not row["interview"] or not row["interview"]["invitation_sent_at"])
                for row in payloads
            ),
            "selected_candidates": sum(
                row["application_status"] in ("selected", "onboarding")
                for row in payloads
            ),
            "documents_to_review": sum(
                doc["required"] and doc["status"] in ("pending", "submitted", "rejected")
                for row in payloads for doc in row["documents"]
            ),
            "offers_to_process": sum(
                row["application_status"] == "selected"
                and row["offer"]["status"] not in ("sent",)
                for row in payloads
            ),
            "onboarding_tasks": sum(
                row["application_status"] == "onboarding"
                and (
                    row["offer"]["response"] != "accepted"
                    or row["onboarding"]["background_status"] != "clear"
                    or not row["onboarding"]["bank_details_received"]
                )
                for row in payloads
            ),
            "upcoming_joining": len(upcoming_joining),
        },
        "upcoming_joining": upcoming_joining,
        "cases": payloads,
    }


@router.get("/approvals")
def hr_approval_queue(user: User = Depends(require_roles("hiring_manager")),
                      db: Session = Depends(get_db)):
    cases = db.query(HRCase).filter(
        (HRCase.offer_status == "pending_approval")
        | (HRCase.joining_letter_status == "pending_approval")
    ).order_by(HRCase.updated_at.desc()).all()
    return [_case_payload(db, case) for case in cases]


@router.get("/templates")
def get_templates(user: User = Depends(require_roles("hr_operations")),
                  db: Session = Depends(get_db)):
    rows = {row.kind: row for row in db.query(HRLetterTemplate).all()}
    return {
        kind: {
            "subject_template": rows[kind].subject_template if kind in rows else spec["subject"],
            "body_template": rows[kind].body_template if kind in rows else spec["body"],
            "available_fields": sorted(TEMPLATE_FIELDS[kind]),
        }
        for kind, spec in DEFAULT_TEMPLATES.items()
    }


@router.put("/templates/{kind}")
def update_template(kind: Literal["offer", "joining"], payload: TemplateIn,
                    user: User = Depends(require_roles("hr_operations")),
                    db: Session = Depends(get_db)):
    if "\r" in payload.subject_template or "\n" in payload.subject_template:
        raise _err(422, "invalid_template_subject", "Template subject must be a single line.")
    _template_fields(kind, payload.subject_template, payload.body_template)
    row = db.query(HRLetterTemplate).filter(HRLetterTemplate.kind == kind).first()
    if row:
        row.subject_template = payload.subject_template.strip()
        row.body_template = payload.body_template.strip()
        row.updated_by = user.id
    else:
        row = HRLetterTemplate(
            kind=kind,
            subject_template=payload.subject_template.strip(),
            body_template=payload.body_template.strip(),
            updated_by=user.id,
        )
        db.add(row)
    audit.record(db, user=user, action="hr.template_updated", entity_type="hr_template",
                 entity_id=kind)
    db.commit()
    return {"kind": kind, "updated": True}


@router.put("/cases/{case_id}/interview")
def schedule_interview(case_id: int, payload: InterviewIn,
                       user: User = Depends(require_roles("hr_operations")),
                       db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status != "interview":
        raise _err(409, "interview_not_pending", "Only candidates marked Interview can be scheduled.")
    run, _, resume, _ = _candidate_details(db, case)
    recipient = _candidate_email(resume, payload.recipient)
    interview = case.interview
    if interview is None:
        interview = HRInterview(hr_case_id=case.id, updated_by=user.id)
        db.add(interview)
    interview.scheduled_at = _datetime_utc(payload.scheduled_at)
    interview.mode = payload.mode
    interview.interviewer = payload.interviewer.strip()
    interview.recipient = recipient
    interview.updated_by = user.id
    interview.invitation_sent_at = None
    audit.record(db, user=user, action="hr.interview_scheduled", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"mode": interview.mode, "scheduled_at": interview.scheduled_at.isoformat()})
    db.commit()
    db.refresh(interview)
    return _case_payload(db, case)


@router.post("/cases/{case_id}/interview/invite")
def send_interview_invitation(case_id: int, user: User = Depends(require_roles("hr_operations")),
                              db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    interview = case.interview
    if case.application_status != "interview" or not interview:
        raise _err(409, "interview_not_scheduled", "Schedule an interview before sending an invitation.")
    run, job, _, candidate = _candidate_details(db, case)
    recipient = _candidate_email(None, interview.recipient)
    local_time = _datetime_utc(interview.scheduled_at).astimezone(_IST)
    subject = f"Interview invitation - {job.title if job else 'FairHire role'}"
    body = (
        f"Hello {candidate.display_name if candidate else 'Candidate'},\n\n"
        f"We would like to invite you to interview for {job.title if job else 'the role'}.\n\n"
        f"Date and time: {local_time.strftime('%A, %d %B %Y at %I:%M %p IST')}\n"
        f"Mode: {interview.mode.replace('_', ' ').title()}\n"
        f"Interviewer: {interview.interviewer}\n\n"
        "Please reply to this email if you need to discuss the scheduled time.\n\n"
        f"Regards,\n{settings.company_name} HR"
    )
    _deliver(recipient, subject, body)
    interview.invitation_sent_at = datetime.now(timezone.utc)
    audit.record(db, user=user, action="hr.interview_invitation_simulated", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"recipient": recipient, "mode": interview.mode,
                         "delivery_mode": mail_delivery.DELIVERY_MODE})
    db.commit()
    return {"sent": True, "delivery_mode": mail_delivery.DELIVERY_MODE,
            "case": _case_payload(db, case)}


@router.post("/cases/{case_id}/documents/{document_id}/request")
def request_document(case_id: int, document_id: int, recipient: str | None = None,
                     user: User = Depends(require_roles("hr_operations")),
                     db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    document = db.get(HRDocument, document_id)
    if not document or document.hr_case_id != case.id:
        raise _err(404, "hr_document_not_found", "Requested document was not found.")
    if document.status == "verified":
        raise _err(409, "document_already_verified", "This document has already been verified.")
    run, job, resume, candidate = _candidate_details(db, case)
    address = _candidate_email(resume, recipient)
    subject = f"Documents needed for {job.title if job else 'your application'}"
    body = (
        f"Hello {candidate.display_name if candidate else 'Candidate'},\n\n"
        f"To continue processing your application for {job.title if job else 'the role'}, "
        f"please provide your {document.label} using the secure document-submission channel "
        "provided by our HR team.\n\n"
        "For your protection, do not send PAN, Aadhaar, bank details, or identity-document scans "
        "as ordinary email attachments. Contact HR if you need the approved secure submission link.\n\n"
        f"Regards,\n{settings.company_name} HR"
    )
    _deliver(address, subject, body)
    document.required = True
    document.request_sent_at = datetime.now(timezone.utc)
    document.updated_by = user.id
    audit.record(db, user=user, action="hr.document_request_simulated", entity_type="hr_document",
                 entity_id=document.id, correlation_id=run.correlation_id if run else "",
                 detail={"document_type": document.document_type, "recipient": address,
                         "delivery_mode": mail_delivery.DELIVERY_MODE})
    db.commit()
    return {"sent": True, "delivery_mode": mail_delivery.DELIVERY_MODE,
            "case": _case_payload(db, case)}


@router.patch("/cases/{case_id}/documents/{document_id}")
def update_document(case_id: int, document_id: int, payload: DocumentUpdateIn,
                    user: User = Depends(require_roles("hr_operations")),
                    db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    document = db.get(HRDocument, document_id)
    if not document or document.hr_case_id != case.id:
        raise _err(404, "hr_document_not_found", "HR document was not found.")
    reason = payload.rejection_reason.strip()
    if payload.status == "verified" and document.status != "submitted":
        raise _err(409, "document_not_submitted", "Mark the document Submitted before verifying it.")
    if payload.status == "rejected" and (document.status != "submitted" or not reason):
        raise _err(422, "rejection_reason_required",
                   "A submitted document and a rejection reason are required.")
    document.status = payload.status
    document.rejection_reason = reason if payload.status == "rejected" else ""
    if payload.required is not None:
        document.required = payload.required
    document.updated_by = user.id
    audit.record(db, user=user, action=f"hr.document_{payload.status}", entity_type="hr_document",
                 entity_id=document.id,
                 detail={"document_type": document.document_type,
                         "required": document.required,
                         "rejection_reason": reason if payload.status == "rejected" else ""})
    db.commit()
    return _case_payload(db, case)


@router.post("/cases/{case_id}/offer/preview")
def preview_offer(case_id: int, payload: OfferTermsIn,
                  user: User = Depends(require_roles("hr_operations")),
                  db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status != "selected":
        raise _err(409, "candidate_not_selected", "An offer can only be prepared after recruiter selection.")
    run, job, resume, candidate = _candidate_details(db, case)
    subject, body = _render_template("offer", {
        "candidate_name": candidate.display_name if candidate else "Candidate",
        "job_title": job.title if job else "Role",
        "company_name": settings.company_name,
        "employment_type": payload.employment_type.strip(),
        "location": payload.location.strip(),
        "compensation": payload.compensation.strip(),
        "start_date": payload.start_date.strftime("%d %B %Y"),
    }, db)
    return {"subject": subject, "body": body, "candidate_email": extract_email(resume.extracted_text) if resume else ""}


@router.put("/cases/{case_id}/offer/draft")
def save_offer_draft(case_id: int, payload: LetterDraftIn,
                     user: User = Depends(require_roles("hr_operations")),
                     db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status != "selected":
        raise _err(409, "candidate_not_selected", "An offer can only be saved after recruiter selection.")
    case.offer_subject = payload.subject.strip()
    case.offer_body = payload.body.strip()
    case.offer_start_date = payload.start_date
    case.offer_compensation = payload.compensation.strip()
    case.offer_location = payload.location.strip()
    case.offer_employment_type = payload.employment_type.strip()
    case.offer_status = "pending_approval"
    case.offer_created_by = user.id
    case.offer_approved_by = None
    case.offer_approved_at = None
    case.offer_approval_note = ""
    run, _, _, _ = _candidate_details(db, case)
    audit.record(db, user=user, action="hr.offer_submitted_for_approval", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"start_date": payload.start_date.isoformat()})
    db.commit()
    return _case_payload(db, case)


@router.post("/cases/{case_id}/offer/approve")
def approve_offer(case_id: int, payload: ApprovalIn,
                  user: User = Depends(require_roles("hiring_manager")),
                  db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status != "selected" or case.offer_status != "pending_approval":
        raise _err(409, "offer_not_pending", "Only a selected candidate's pending offer can be reviewed.")
    if case.offer_created_by == user.id:
        raise _err(409, "self_approval_not_allowed", "The offer author cannot approve their own offer.")
    case.offer_status = "approved" if payload.decision == "approve" else "changes_requested"
    case.offer_approved_by = user.id if payload.decision == "approve" else None
    case.offer_approved_at = datetime.now(timezone.utc) if payload.decision == "approve" else None
    case.offer_approval_note = payload.note.strip()
    audit.record(db, user=user, action=f"hr.offer_{payload.decision}", entity_type="hr_case",
                 entity_id=case.id, detail={"note": payload.note.strip()})
    db.commit()
    return _case_payload(db, case)


@router.post("/cases/{case_id}/offer/send")
def send_offer(case_id: int, recipient: str | None = None,
               user: User = Depends(require_roles("hr_operations")),
               db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status != "selected" or case.offer_status != "approved":
        raise _err(409, "offer_not_approved", "A hiring manager must approve the offer before it is sent.")
    if not case.offer_subject.strip() or not case.offer_body.strip():
        raise _err(409, "offer_draft_missing", "Prepare an offer draft before sending it.")
    run, _, resume, _ = _candidate_details(db, case)
    address = _candidate_email(resume, recipient)
    _deliver(address, case.offer_subject, case.offer_body)
    case.offer_status = "sent"
    case.offer_sent_at = datetime.now(timezone.utc)
    case.offer_response = "pending"
    case.application_status = "onboarding"
    audit.record(db, user=user, action="hr.offer_simulated", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"recipient": address, "delivery_mode": mail_delivery.DELIVERY_MODE})
    db.commit()
    return {"sent": True, "delivery_mode": mail_delivery.DELIVERY_MODE,
            "case": _case_payload(db, case)}


def _joining_ready(case: HRCase) -> bool:
    return (
        case.application_status == "onboarding"
        and case.offer_sent_at is not None
        and case.offer_response == "accepted"
        and case.joining_date is not None
    )


@router.put("/cases/{case_id}/onboarding")
def update_onboarding(case_id: int, payload: OnboardingUpdateIn,
                      user: User = Depends(require_roles("hr_operations")),
                      db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status not in ("onboarding", "selected"):
        raise _err(409, "candidate_not_in_processing",
                   "Onboarding can only be updated for a selected candidate with an offer.")
    if payload.offer_response != "pending" and case.offer_status != "sent":
        raise _err(409, "offer_not_sent", "Record an offer response only after the offer is sent.")
    if payload.joined and not case.joining_sent_at:
        raise _err(409, "joining_letter_required", "Send the approved joining letter before marking Joined.")

    case.offer_response = payload.offer_response
    case.background_status = payload.background_status
    case.bank_details_received = payload.bank_details_received
    case.joining_date = payload.joining_date
    case.application_status = "joined" if payload.joined else (
        "onboarding" if case.offer_status == "sent" else "selected"
    )
    run, _, _, _ = _candidate_details(db, case)
    audit.record(db, user=user, action="hr.onboarding_updated", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={
                     "offer_response": case.offer_response,
                     "background_status": case.background_status,
                     "bank_details_received": case.bank_details_received,
                     "joining_date": case.joining_date.isoformat() if case.joining_date else None,
                     "joined": payload.joined,
                 })
    db.commit()
    return _case_payload(db, case)


@router.post("/cases/{case_id}/joining-letter/preview")
def preview_joining_letter(case_id: int, user: User = Depends(require_roles("hr_operations")),
                           db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if not _joining_ready(case):
        raise _err(409, "onboarding_incomplete",
                   "Record an accepted offer and joining date before preparing the joining letter.")
    _, job, _, candidate = _candidate_details(db, case)
    subject, body = _render_template("joining", {
        "candidate_name": candidate.display_name if candidate else "Candidate",
        "job_title": job.title if job else "Role",
        "company_name": settings.company_name,
        "joining_date": case.joining_date.strftime("%d %B %Y"),
    }, db)
    return {"subject": subject, "body": body}


@router.put("/cases/{case_id}/joining-letter/draft")
def save_joining_draft(case_id: int, payload: JoiningDraftIn,
                       user: User = Depends(require_roles("hr_operations")),
                       db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if not _joining_ready(case):
        raise _err(409, "onboarding_incomplete",
                   "Record an accepted offer and joining date before saving the joining letter.")
    case.joining_subject = payload.subject.strip()
    case.joining_body = payload.body.strip()
    case.joining_letter_status = "pending_approval"
    case.joining_created_by = user.id
    case.joining_approved_by = None
    case.joining_approved_at = None
    case.joining_approval_note = ""
    run, _, _, _ = _candidate_details(db, case)
    audit.record(db, user=user, action="hr.joining_letter_submitted_for_approval",
                 entity_type="hr_case", entity_id=case.id,
                 correlation_id=run.correlation_id if run else "")
    db.commit()
    return _case_payload(db, case)


@router.post("/cases/{case_id}/joining-letter/approve")
def approve_joining_letter(case_id: int, payload: ApprovalIn,
                           user: User = Depends(require_roles("hiring_manager")),
                           db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if not _joining_ready(case) or case.joining_letter_status != "pending_approval":
        raise _err(409, "joining_letter_not_pending",
                   "Only a joining letter for an accepted offer can be reviewed.")
    if case.joining_created_by == user.id:
        raise _err(409, "self_approval_not_allowed", "The letter author cannot approve their own letter.")
    case.joining_letter_status = "approved" if payload.decision == "approve" else "changes_requested"
    case.joining_approved_by = user.id if payload.decision == "approve" else None
    case.joining_approved_at = datetime.now(timezone.utc) if payload.decision == "approve" else None
    case.joining_approval_note = payload.note.strip()
    audit.record(db, user=user, action=f"hr.joining_letter_{payload.decision}",
                 entity_type="hr_case", entity_id=case.id,
                 detail={"note": payload.note.strip()})
    db.commit()
    return _case_payload(db, case)


@router.post("/cases/{case_id}/joining-letter/send")
def send_joining_letter(case_id: int, recipient: str | None = None,
                        user: User = Depends(require_roles("hr_operations")),
                        db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if not _joining_ready(case) or case.joining_letter_status != "approved":
        raise _err(409, "joining_letter_not_approved",
                   "A hiring manager must approve the joining letter after onboarding checks are complete.")
    run, _, resume, _ = _candidate_details(db, case)
    address = _candidate_email(resume, recipient)
    _deliver(address, case.joining_subject, case.joining_body)
    case.joining_letter_status = "sent"
    case.joining_sent_at = datetime.now(timezone.utc)
    audit.record(db, user=user, action="hr.joining_letter_simulated", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"recipient": address, "delivery_mode": mail_delivery.DELIVERY_MODE})
    db.commit()
    return {"sent": True, "delivery_mode": mail_delivery.DELIVERY_MODE,
            "case": _case_payload(db, case)}
