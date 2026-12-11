"""HR operations for interviews, document tracking, offers, and onboarding."""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user, require_roles
from app.database.connection import get_db
from app.database.models import (
    Candidate, HRActionRequest, HRCase, HRDocument, HRInterview, Job,
    OfferLetter, OutboxMessage, Resume, ScreeningRun, User,
)
from app.services import audit, mail_delivery
from app.services.communication import draft_interview_invitation, extract_email
from app.services.model_usage import record_model_usage
from app.services.offer_letter_pdf import offer_letter_filename, render_offer_letter_pdf

router = APIRouter(prefix="/hr", tags=["hr-operations"])

DEFAULT_LETTERS = {
    "joining": {
        "subject": "Joining Details | {{job_title}}",
        "body": (
            "Dear {{candidate_name}},\n\n"
            "Greetings from {{company_name}}!\n\n"
            "We are pleased to confirm your joining as {{job_title}} on {{joining_date}}.\n\n"
            "Our HR team will share your reporting time, location, and any required first-day "
            "instructions through the appropriate company channel. Please bring only the documents "
            "that HR has specifically requested. Do not send identity or bank documents by email.\n\n"
            "If you have questions or need to discuss your joining arrangements, please reply to "
            "this message so our HR team can assist you.\n\n"
            "We look forward to welcoming you to {{company_name}}.\n\n"
            "Best regards,\n"
            "Talent Acquisition & Recruitment\n"
            "{{company_name}}"
        ),
    },
}
LETTER_FIELDS = {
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


class InterviewMessageIn(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=12000)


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
    department: str = Field(default="", max_length=160)
    reporting_manager: str = Field(default="", max_length=160)
    acceptance_deadline: date | None = None
    company_email: str = Field(default="", max_length=200)
    company_website: str = Field(default="", max_length=300)


class LetterDraftIn(OfferTermsIn):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=12000)


class JoiningDraftIn(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=12000)


class ApprovalIn(BaseModel):
    decision: Literal["approve", "changes_requested"]
    note: str = Field(default="", max_length=1000)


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


def _offer_letter(db: Session, case: HRCase) -> OfferLetter | None:
    return (db.query(OfferLetter)
            .filter(OfferLetter.hr_case_id == case.id).first())


def _offer_state(case: HRCase, letter: OfferLetter | None) -> str:
    """One lowercase status for the existing HR screens, backed by OfferLetter when present."""
    if letter:
        return {
            "PENDING_MANAGER_APPROVAL": "pending_approval",
            "MANAGER_APPROVED": "approved",
            "CHANGES_REQUESTED": "changes_requested",
            "SENT_TO_CANDIDATE": "sent",
        }.get(letter.status, case.offer_status)
    return case.offer_status


def _outbox_payload(message: OutboxMessage) -> dict:
    return {
        "id": message.id,
        "kind": message.kind,
        "recipient": message.recipient,
        "subject": message.subject,
        "body": message.body,
        "status": message.status,
        "delivery_mode": message.delivery_mode,
        "offer_letter_id": message.offer_letter_id,
        "hr_case_id": message.hr_case_id,
        "screening_run_id": message.screening_run_id,
        "created_by": message.created_by,
        "created_at": _datetime_iso(message.created_at),
        "attachment": (
            {
                "filename": message.attachment_filename,
                "size_bytes": len(message.attachment_data or b""),
            }
            if message.attachment_filename else None
        ),
    }


def _task_payload(db: Session, task: HRActionRequest) -> dict:
    case = db.get(HRCase, task.hr_case_id)
    run, job, resume, candidate = _candidate_details(db, case) if case else (None, None, None, None)
    requester = db.get(User, task.requested_by) if task.requested_by else None
    return {
        "id": task.id,
        "kind": task.kind,
        "message": task.message,
        "priority": task.priority,
        "status": task.status,
        "requested_by": requester.name if requester else "Recruiter",
        "created_at": _datetime_iso(task.created_at),
        "resolved_at": _datetime_iso(task.resolved_at),
        "resolution_note": task.resolution_note,
        "hr_case_id": task.hr_case_id,
        "screening_id": task.screening_run_id,
        "candidate_label": (
            case.applicant_name.strip()
            if case and case.applicant_name.strip()
            else (candidate.display_name if candidate else "Candidate")
        ),
        "candidate_reference": f"CAND-{resume.candidate_id:03d}" if resume else None,
        "job_title": job.title if job else "Role",
    }


def _candidate_email(
    resume: Resume | None,
    override: str | None = None,
    case: HRCase | None = None,
    *,
    validate: bool = True,
) -> str:
    """Resolve the candidate e-mail from an explicit value, the application form, then the resume."""
    recipient = (
        override
        or (case.applicant_email if case else "")
        or (extract_email(resume.extracted_text) if resume else "")
    ).strip()
    if validate and not _EMAIL.fullmatch(recipient):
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


def _approval_urgency(case: HRCase) -> dict | None:
    """Colour a pending manager approval by how long it has waited for a decision."""
    if not (
        case.offer_status == "pending_approval"
        or case.joining_letter_status == "pending_approval"
    ):
        return None
    since = case.updated_at or case.created_at
    if since is None:
        return None
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    hours = max(0.0, (datetime.now(timezone.utc) - since).total_seconds() / 3600)
    if hours >= 48:
        tone, label = "red", "Urgent"
    elif hours >= 24:
        tone, label = "amber", "Follow up"
    else:
        tone, label = "green", "New"
    return {
        "tone": tone,
        "label": label,
        "pending_hours": round(hours, 1),
        "since": _datetime_iso(since),
    }


def _store_outbox(db: Session, *, case: HRCase, run: ScreeningRun | None, kind: str,
                  recipient: str, subject: str, body: str, delivery: str, user_id: int,
                  offer_letter_id: int | None = None,
                  attachment_filename: str = "",
                  attachment_data: bytes | None = None) -> OutboxMessage:
    """Keep one auditable outbox copy for every confirmed HR e-mail."""
    message = OutboxMessage(
        offer_letter_id=offer_letter_id,
        hr_case_id=case.id,
        screening_run_id=run.id if run else None,
        kind=kind,
        recipient=recipient,
        subject=subject.strip()[:200],
        body=body,
        status="SENT_TO_CANDIDATE",
        delivery_mode=delivery,
        attachment_filename=attachment_filename,
        attachment_data=attachment_data,
        created_by=user_id,
    )
    db.add(message)
    return message


def _case_payload(db: Session, case: HRCase) -> dict:
    run, job, resume, candidate = _candidate_details(db, case)
    interview = case.interview
    decision = run.decision if run else None
    reviewer = db.get(User, decision.reviewer_id) if decision else None
    letter = _offer_letter(db, case)
    outbox = (db.query(OutboxMessage)
              .filter(OutboxMessage.hr_case_id == case.id, OutboxMessage.kind == "offer")
              .order_by(OutboxMessage.id.desc()).first())
    return {
        "id": case.id,
        "screening_id": run.id if run else None,
        "candidate_label": (
            case.applicant_name.strip()
            if case.applicant_name.strip()
            else (candidate.display_name if candidate else "Candidate")
        ),
        "candidate_reference": f"CAND-{resume.candidate_id:03d}" if resume else None,
        "candidate_email": (
            case.applicant_email or (extract_email(resume.extracted_text) if resume else "")
        ),
        "applicant_phone": case.applicant_phone,
        "application_source": case.application_source,
        "job_title": job.title if job else "Role",
        "application_status": case.application_status,
        "created_at": _datetime_iso(case.created_at),
        "approval_urgency": _approval_urgency(case),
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
            "delivery_mode": interview.delivery_mode if interview.invitation_sent_at else None,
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
                "delivery_mode": document.delivery_mode if document.request_sent_at else None,
            }
            for document in case.documents
        ],
        "offer": {
            "status": _offer_state(case, letter),
            "letter_id": letter.id if letter else None,
            "letter_version": letter.version if letter else None,
            "outbox_id": outbox.id if outbox else None,
            "subject": case.offer_subject,
            "body": case.offer_body,
            "start_date": case.offer_start_date.isoformat() if case.offer_start_date else None,
            "compensation": case.offer_compensation,
            "location": case.offer_location,
            "employment_type": case.offer_employment_type,
            "details": (letter.details or {}) if letter else {},
            "approval_note": case.offer_approval_note,
            "sent_at": _datetime_iso(case.offer_sent_at),
            "delivery_mode": case.offer_delivery_mode if case.offer_sent_at else None,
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
            "joining_delivery_mode": case.joining_delivery_mode if case.joining_sent_at else None,
        },
    }


def _render_default_letter(kind: str, context: dict) -> tuple[str, str]:
    if kind == "offer":
        job_title = context["job_title"]
        company_name = context["company_name"]
        lines = [
            f"Dear {context['candidate_name']},",
            "",
            "Congratulations!",
            "",
            f"We are pleased to formally extend an offer of employment to you for the position of "
            f"{job_title} at {company_name}.",
            "",
            "Following the successful completion of our selection process, we are delighted to "
            "welcome you to our team. We believe your skills, qualifications, and experience will "
            "be a valuable addition to our organization.",
            "",
            "Please find below the key details of your employment offer:",
            "",
            "POSITION DETAILS",
            f"- Designation: {job_title}",
            f"- Employment Type: {context['employment_type']}",
        ]
        if context["department"]:
            lines.append(f"- Department: {context['department']}")
        lines.extend([
            f"- Work Location: {context['location']}",
            f"- Annual Compensation: {context['compensation']}",
            f"- Proposed Date of Joining: {context['start_date']}",
        ])
        if context["reporting_manager"]:
            lines.append(f"- Reporting To: {context['reporting_manager']}")
        deadline = (
            f" on or before {context['acceptance_deadline']}"
            if context["acceptance_deadline"] else ""
        )
        lines.extend([
            "",
            "OFFER ACCEPTANCE",
            "We request you to carefully review the above details and confirm your acceptance of "
            f"this offer by replying to this email{deadline}.",
            "",
            "Upon receiving your confirmation, our HR team will share the formal appointment "
            "documentation and further onboarding instructions, including the necessary "
            "documentation and joining formalities. Please do not send sensitive identity or "
            "banking documents by replying to this email; HR will provide an approved secure "
            "submission channel when needed.",
            "",
            "Please note that this offer is subject to the company's employment policies, "
            "applicable verification procedures, and the terms and conditions outlined in the "
            "formal employment agreement.",
            "",
            f"We look forward to having you on board and wish you a successful and rewarding "
            f"journey with {company_name}.",
            "",
            "Congratulations once again!",
            "",
            "Warm regards,",
            "Human Resources Department",
            company_name,
        ])
        if context["company_email"]:
            lines.append(context["company_email"])
        if context["company_website"]:
            lines.append(context["company_website"])
        return f"Offer of Employment | {job_title}", "\n".join(lines)

    template = DEFAULT_LETTERS[kind]
    fields = LETTER_FIELDS[kind]

    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in fields:
            raise _err(422, "unknown_letter_field", f"Letter field '{key}' is not supported.")
        return str(context.get(key, ""))

    return (
        _PLACEHOLDER.sub(replace, template["subject"]),
        _PLACEHOLDER.sub(replace, template["body"]),
    )


def _deliver(recipient: str, subject: str, body: str,
             attachments: list[tuple[str, bytes, str]] | None = None) -> str:
    try:
        if attachments:
            result = mail_delivery.deliver_email(
                recipient, subject, body, attachments=attachments
            )
        else:
            result = mail_delivery.deliver_email(recipient, subject, body)
        return result["delivery_mode"]
    except ValueError as exc:
        raise _err(422, "invalid_email_header", str(exc))
    except mail_delivery.EmailDeliveryError as exc:
        raise _err(502, "email_delivery_failed", str(exc))


@router.get("/dashboard")
def hr_dashboard(user: User = Depends(get_current_user),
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
    pending_tasks = (db.query(HRActionRequest)
                     .filter(HRActionRequest.status == "pending")
                     .order_by(HRActionRequest.priority.desc(), HRActionRequest.id.desc())
                     .all())
    outbox = db.query(OutboxMessage).order_by(OutboxMessage.id.desc()).all()
    return {
        "delivery_mode": mail_delivery.delivery_mode(),
        "notifications": [_task_payload(db, task) for task in pending_tasks],
        "outbox": [_outbox_payload(message) for message in outbox],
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


@router.get("/notifications")
def hr_notifications(user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    tasks = (db.query(HRActionRequest)
             .filter(HRActionRequest.status == "pending")
             .order_by(HRActionRequest.priority.desc(), HRActionRequest.id.desc()).all())
    return [_task_payload(db, task) for task in tasks]


class NotificationResolveIn(BaseModel):
    note: str = Field(default="", max_length=1000)


@router.post("/notifications/{task_id}/resolve")
def resolve_notification(task_id: int, payload: NotificationResolveIn,
                         user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    task = db.get(HRActionRequest, task_id)
    if not task:
        raise _err(404, "task_not_found", "HR task not found.")
    if task.status == "resolved":
        raise _err(409, "task_already_resolved", "This task is already resolved.")
    task.status = "resolved"
    task.resolved_by = user.id
    task.resolved_at = datetime.now(timezone.utc)
    task.resolution_note = payload.note.strip()
    audit.record(db, user=user, action="hr.task_resolved", entity_type="hr_task",
                 entity_id=task.id, detail={"kind": task.kind, "note": payload.note.strip()})
    db.commit()
    return _task_payload(db, task)


@router.get("/outbox")
def get_outbox(user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    rows = db.query(OutboxMessage).order_by(OutboxMessage.id.desc()).all()
    return [_outbox_payload(message) for message in rows]


@router.get("/outbox/{message_id}")
def get_outbox_message(message_id: int,
                       user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    message = db.get(OutboxMessage, message_id)
    if not message:
        raise _err(404, "outbox_message_not_found", "Outbox message not found.")
    return _outbox_payload(message)


@router.get("/outbox/{message_id}/download")
def download_outbox_message(message_id: int,
                            user: User = Depends(get_current_user),
                            db: Session = Depends(get_db)):
    from fastapi import Response

    message = db.get(OutboxMessage, message_id)
    if not message:
        raise _err(404, "outbox_message_not_found", "Outbox message not found.")
    text = (
        f"To: {message.recipient}\nSubject: {message.subject}\n"
        f"Status: {message.status}\nDelivery: {message.delivery_mode}\n\n{message.body}\n"
    )
    filename = f"fairhire-{message.kind}-{message.id}.txt"
    return Response(
        content=text, media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/outbox/{message_id}/attachment")
def download_outbox_attachment(
    message_id: int,
    download: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the stored PDF attachment; inline by default so it can preview in the browser."""
    from fastapi import Response

    message = db.get(OutboxMessage, message_id)
    if not message:
        raise _err(404, "outbox_message_not_found", "Outbox message not found.")
    if not message.attachment_data or not message.attachment_filename:
        raise _err(404, "outbox_attachment_not_found",
                   "No attachment is stored for this message.")
    disposition = "attachment" if download else "inline"
    return Response(
        content=message.attachment_data,
        media_type="application/pdf",
        headers={
            "Content-Disposition":
                f'{disposition}; filename="{message.attachment_filename}"'
        },
    )


@router.put("/cases/{case_id}/interview")
def schedule_interview(case_id: int, payload: InterviewIn,
                       user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status != "interview":
        raise _err(409, "interview_not_pending", "Only candidates marked Interview can be scheduled.")
    run, _, resume, _ = _candidate_details(db, case)
    recipient = _candidate_email(resume, payload.recipient, case)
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
    interview.delivery_mode = "simulated"
    audit.record(db, user=user, action="hr.interview_scheduled", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"mode": interview.mode, "scheduled_at": interview.scheduled_at.isoformat()})
    db.commit()
    db.refresh(interview)
    return _case_payload(db, case)


def _interview_invitation_copy(
    *, db: Session, case: HRCase, scheduled_at: datetime, mode: str,
    interviewer: str, recipient_override: str | None,
) -> dict[str, str]:
    run, job, resume, candidate = _candidate_details(db, case)
    recipient = _candidate_email(resume, recipient_override, case)
    local_time = _datetime_utc(scheduled_at).astimezone(_IST)
    job_title = job.title if job else "FairHire role"
    mode_label = {
        "video": "Video Conference",
        "phone": "Phone",
        "in_person": "In Person",
    }.get(mode, mode.replace("_", " ").title())
    meeting_details = {
        "video": (
            "The video-conferencing link and joining instructions will be shared before the "
            "scheduled interview."
        ),
        "phone": "Our team will coordinate the call details with you before the interview.",
        "in_person": "Our team will share the venue and arrival instructions before the interview.",
    }.get(mode, "Our team will share any joining instructions before the interview.")
    draft = draft_interview_invitation(
        candidate_name=(
            case.applicant_name.strip()
            if case.applicant_name.strip()
            else (candidate.display_name if candidate else "Candidate")
        ),
        job_title=job_title,
        company_name=settings.company_name,
        interview_date=local_time.strftime("%A, %d %B %Y"),
        interview_time=local_time.strftime("%I:%M %p"),
        interview_mode=mode_label,
        interviewer=interviewer,
        meeting_details=meeting_details,
    )
    record_model_usage(
        db,
        provider="google",
        model=draft.get("model", ""),
        operation="interview_communication",
        usage=draft.get("usage"),
        screening_run_id=run.id if run else None,
    )
    return {"recipient": recipient, **draft}


@router.post("/cases/{case_id}/interview/preview")
def preview_interview_invitation(case_id: int, payload: InterviewIn,
                                 user: User = Depends(get_current_user),
                                 db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status != "interview":
        raise _err(409, "interview_not_pending", "Only candidates marked Interview can be scheduled.")
    return _interview_invitation_copy(
        db=db, case=case, scheduled_at=payload.scheduled_at, mode=payload.mode,
        interviewer=payload.interviewer.strip(), recipient_override=payload.recipient,
    )


@router.post("/cases/{case_id}/interview/invite")
def send_interview_invitation(case_id: int, payload: InterviewMessageIn | None = None,
                              user: User = Depends(require_roles("hr_operations")),
                              db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    interview = case.interview
    if case.application_status != "interview" or not interview:
        raise _err(409, "interview_not_scheduled", "Schedule an interview before sending an invitation.")
    run, job, _, candidate = _candidate_details(db, case)
    message_copy = _interview_invitation_copy(
        db=db, case=case, scheduled_at=interview.scheduled_at, mode=interview.mode,
        interviewer=interview.interviewer, recipient_override=interview.recipient,
    )
    if payload and bool(payload.subject) != bool(payload.body):
        raise _err(422, "incomplete_message", "Both subject and body are required when editing the invitation.")
    recipient = message_copy["recipient"]
    subject = payload.subject if payload and payload.subject else message_copy["subject"]
    body = payload.body if payload and payload.body else message_copy["body"]
    delivery = _deliver(recipient, subject, body)
    interview.invitation_sent_at = datetime.now(timezone.utc)
    interview.delivery_mode = delivery
    message = _store_outbox(
        db, case=case, run=run, kind="interview_invitation", recipient=recipient,
        subject=subject, body=body, delivery=delivery, user_id=user.id,
    )
    audit.record(db, user=user, action="hr.interview_invitation_sent", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"recipient": recipient, "mode": interview.mode,
                         "delivery_mode": delivery})
    db.commit()
    db.refresh(message)
    return {"sent": True, "delivery_mode": delivery,
            "outbox_message": _outbox_payload(message),
            "case": _case_payload(db, case)}


@router.post("/cases/{case_id}/documents/request")
def request_documents(case_id: int, recipient: str | None = None,
                      user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status not in ("selected", "onboarding"):
        raise _err(409, "documents_not_pending",
                   "Documents can only be requested for selected candidates.")
    documents = [
        document for document in case.documents
        if document.status in ("pending", "rejected")
    ]
    if not documents:
        raise _err(409, "no_documents_to_request",
                   "There are no outstanding documents to request.")
    run, job, resume, candidate = _candidate_details(db, case)
    address = _candidate_email(resume, recipient, case)
    subject = f"Documents needed for {job.title if job else 'your application'}"
    requested_list = "\n".join(f"- {document.label}" for document in documents)
    body = (
        f"Hello {candidate.display_name if candidate else 'Candidate'},\n\n"
        f"To continue processing your application for {job.title if job else 'the role'}, "
        "please provide the following outstanding documents using the secure "
        f"document-submission channel provided by our HR team:\n\n{requested_list}\n\n"
        "For your protection, do not send PAN, Aadhaar, bank details, or identity-document scans "
        "as ordinary email attachments. Contact HR if you need the approved secure submission link.\n\n"
        f"Regards,\n{settings.company_name} HR"
    )
    delivery = _deliver(address, subject, body)
    requested_at = datetime.now(timezone.utc)
    for document in documents:
        document.required = True
        document.request_sent_at = requested_at
        document.delivery_mode = delivery
        document.updated_by = user.id
    message = _store_outbox(
        db, case=case, run=run, kind="document_request", recipient=address,
        subject=subject, body=body, delivery=delivery, user_id=user.id,
    )
    audit.record(db, user=user, action="hr.document_request_sent", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"document_types": [document.document_type for document in documents],
                         "recipient": address, "delivery_mode": delivery})
    db.commit()
    db.refresh(message)
    return {"sent": True, "delivery_mode": delivery,
            "outbox_message": _outbox_payload(message),
            "requested_documents": [document.document_type for document in documents],
            "case": _case_payload(db, case)}


@router.patch("/cases/{case_id}/documents/{document_id}")
def update_document(case_id: int, document_id: int, payload: DocumentUpdateIn,
                    user: User = Depends(get_current_user),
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
                  user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status != "selected":
        raise _err(409, "candidate_not_selected", "An offer can only be prepared after recruiter selection.")
    run, job, resume, candidate = _candidate_details(db, case)
    subject, body = _render_default_letter("offer", {
        "candidate_name": candidate.display_name if candidate else "Candidate",
        "job_title": job.title if job else "Role",
        "company_name": settings.company_name,
        "employment_type": payload.employment_type.strip(),
        "location": payload.location.strip(),
        "compensation": payload.compensation.strip(),
        "start_date": payload.start_date.strftime("%d %B %Y"),
        "department": payload.department.strip(),
        "reporting_manager": payload.reporting_manager.strip(),
        "acceptance_deadline": (
            payload.acceptance_deadline.strftime("%d %B %Y")
            if payload.acceptance_deadline else ""
        ),
        "company_email": payload.company_email.strip(),
        "company_website": payload.company_website.strip(),
    })
    return {
        "subject": subject,
        "body": body,
        "candidate_email": _candidate_email(resume, None, case, validate=False),
    }


@router.put("/cases/{case_id}/offer/draft")
def save_offer_draft(case_id: int, payload: LetterDraftIn,
                     user: User = Depends(get_current_user),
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
    details = {
        "department": payload.department.strip(),
        "reporting_manager": payload.reporting_manager.strip(),
        "acceptance_deadline": (
            payload.acceptance_deadline.isoformat()
            if payload.acceptance_deadline else ""
        ),
        "company_email": payload.company_email.strip(),
        "company_website": payload.company_website.strip(),
    }
    case.offer_status = "pending_approval"
    case.offer_created_by = user.id
    case.offer_approved_by = None
    case.offer_approved_at = None
    case.offer_approval_note = ""
    letter = _offer_letter(db, case)
    if letter:
        letter.version += 1
        letter.subject = case.offer_subject
        letter.body = case.offer_body
        letter.start_date = payload.start_date
        letter.employment_type = case.offer_employment_type
        letter.location = case.offer_location
        letter.compensation = case.offer_compensation
        letter.details = details
        letter.status = "PENDING_MANAGER_APPROVAL"
        letter.created_by = user.id
        letter.approved_by = None
        letter.approved_at = None
        letter.approval_note = ""
    else:
        letter = OfferLetter(
            hr_case_id=case.id, subject=case.offer_subject, body=case.offer_body,
            start_date=payload.start_date, employment_type=case.offer_employment_type,
            location=case.offer_location, compensation=case.offer_compensation,
            details=details,
            status="PENDING_MANAGER_APPROVAL", created_by=user.id,
        )
        db.add(letter)
    run, _, _, _ = _candidate_details(db, case)
    audit.record(db, user=user, action="hr.offer_submitted_for_approval", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"start_date": payload.start_date.isoformat(),
                         "offer_letter_version": letter.version})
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
    letter = _offer_letter(db, case)
    if not letter and case.offer_subject:
        letter = OfferLetter(
            hr_case_id=case.id, subject=case.offer_subject, body=case.offer_body,
            start_date=case.offer_start_date, employment_type=case.offer_employment_type,
            location=case.offer_location, compensation=case.offer_compensation,
            status="PENDING_MANAGER_APPROVAL", created_by=case.offer_created_by,
        )
        db.add(letter)
    if letter:
        letter.status = "MANAGER_APPROVED" if payload.decision == "approve" else "CHANGES_REQUESTED"
        letter.approved_by = user.id if payload.decision == "approve" else None
        letter.approved_at = datetime.now(timezone.utc) if payload.decision == "approve" else None
        letter.approval_note = payload.note.strip()
    audit.record(db, user=user, action=f"hr.offer_{payload.decision}", entity_type="hr_case",
                 entity_id=case.id, detail={"note": payload.note.strip()})
    db.commit()
    return _case_payload(db, case)


@router.post("/cases/{case_id}/offer/send")
def send_offer(case_id: int, recipient: str | None = None,
               user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    letter = _offer_letter(db, case)
    approved = (
        (letter is not None and letter.status == "MANAGER_APPROVED")
        or (letter is None and case.offer_status == "approved")
    )
    if case.application_status != "selected" or not approved:
        raise _err(409, "offer_not_approved", "A hiring manager must approve the offer before it is sent.")
    if not case.offer_subject.strip() or not case.offer_body.strip():
        raise _err(409, "offer_draft_missing", "Prepare an offer draft before sending it.")
    run, job, resume, candidate = _candidate_details(db, case)
    address = _candidate_email(resume, recipient, case)
    candidate_name = (
        case.applicant_name.strip()
        or (candidate.display_name if candidate else "Candidate")
    )
    job_title = job.title if job else "the role"
    reference = f"CAND-{resume.candidate_id:03d}" if resume else ""
    attachment_name = offer_letter_filename(candidate_name, job_title)
    attachment = render_offer_letter_pdf(
        subject=case.offer_subject,
        body=case.offer_body,
        candidate_name=candidate_name,
        job_title=job_title,
        reference=reference,
    )
    delivery = _deliver(
        address, case.offer_subject, case.offer_body, [(attachment_name, attachment, "pdf")]
    )
    case.offer_status = "sent"
    case.offer_sent_at = datetime.now(timezone.utc)
    case.offer_delivery_mode = delivery
    case.offer_response = "pending"
    case.application_status = "onboarding"
    if letter:
        letter.status = "SENT_TO_CANDIDATE"
    message = _store_outbox(
        db, case=case, run=run, kind="offer", recipient=address,
        subject=case.offer_subject, body=case.offer_body, delivery=delivery,
        user_id=user.id, offer_letter_id=letter.id if letter else None,
        attachment_filename=attachment_name, attachment_data=attachment,
    )
    audit.record(db, user=user, action="hr.offer_sent", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"recipient": address, "delivery_mode": delivery,
                         "attachment": attachment_name, "outbox": True})
    db.commit()
    db.refresh(message)
    return {"sent": True, "delivery_mode": delivery,
            "outbox_message": _outbox_payload(message),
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
                      user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if case.application_status not in ("onboarding", "selected"):
        raise _err(409, "candidate_not_in_processing",
                   "Onboarding can only be updated for a selected candidate with an offer.")
    if payload.offer_response != "pending" and case.offer_status != "sent":
        raise _err(409, "offer_not_sent", "Record an offer response only after the offer is sent.")
    if payload.joined and not case.joining_sent_at:
        raise _err(409, "joining_letter_required", "Send the approved joining letter before marking Joined.")
    previous_joining_date = case.joining_date
    previous_response = case.offer_response
    if payload.joined and (
        payload.offer_response != "accepted"
        or previous_joining_date != payload.joining_date
    ):
        raise _err(409, "joining_details_changed",
                   "Keep the accepted offer response and the joining date used for the sent "
                   "joining letter before marking the candidate Joined.")

    case.offer_response = payload.offer_response
    case.background_status = payload.background_status
    case.bank_details_received = payload.bank_details_received
    case.joining_date = payload.joining_date
    case.application_status = "joined" if payload.joined else (
        "onboarding" if case.offer_status == "sent" else "selected"
    )
    if (
        previous_joining_date != case.joining_date
        or previous_response != case.offer_response
    ) and case.joining_letter_status != "not_started":
        # The joining letter embeds the accepted response and joining date. A later change must
        # invalidate the old draft/approval so stale wording cannot be sent or stay "sent".
        case.joining_letter_status = "not_started"
        case.joining_subject = ""
        case.joining_body = ""
        case.joining_created_by = None
        case.joining_approved_by = None
        case.joining_approved_at = None
        case.joining_approval_note = ""
        case.joining_sent_at = None
        case.joining_delivery_mode = "simulated"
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
def preview_joining_letter(case_id: int, user: User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if not _joining_ready(case):
        raise _err(409, "onboarding_incomplete",
                   "Record an accepted offer and joining date before preparing the joining letter.")
    _, job, _, candidate = _candidate_details(db, case)
    subject, body = _render_default_letter("joining", {
        "candidate_name": candidate.display_name if candidate else "Candidate",
        "job_title": job.title if job else "Role",
        "company_name": settings.company_name,
        "joining_date": case.joining_date.strftime("%d %B %Y"),
    })
    return {"subject": subject, "body": body}


@router.put("/cases/{case_id}/joining-letter/draft")
def save_joining_draft(case_id: int, payload: JoiningDraftIn,
                       user: User = Depends(get_current_user),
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
                        user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    if not _joining_ready(case) or case.joining_letter_status != "approved":
        raise _err(409, "joining_letter_not_approved",
                   "A hiring manager must approve the joining letter after onboarding checks are complete.")
    run, _, resume, _ = _candidate_details(db, case)
    address = _candidate_email(resume, recipient, case)
    delivery = _deliver(address, case.joining_subject, case.joining_body)
    case.joining_letter_status = "sent"
    case.joining_sent_at = datetime.now(timezone.utc)
    case.joining_delivery_mode = delivery
    message = _store_outbox(
        db, case=case, run=run, kind="joining_letter", recipient=address,
        subject=case.joining_subject, body=case.joining_body, delivery=delivery,
        user_id=user.id,
    )
    audit.record(db, user=user, action="hr.joining_letter_sent", entity_type="hr_case",
                 entity_id=case.id, correlation_id=run.correlation_id if run else "",
                 detail={"recipient": address, "delivery_mode": delivery})
    db.commit()
    db.refresh(message)
    return {"sent": True, "delivery_mode": delivery,
            "outbox_message": _outbox_payload(message),
            "case": _case_payload(db, case)}
