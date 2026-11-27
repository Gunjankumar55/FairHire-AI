"""Screening workflow API: start, inspect, human review, final report, audit and dashboard.

The LangGraph interrupt is real: `POST /screenings` runs until the human_review node pauses, and
`POST /screenings/{id}/review` resumes the same persisted thread with Command(resume=...).
"""
import csv
import io
import json
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user, has_role, require_roles, user_roles
from app.database.connection import get_db
from app.database.models import (Assessment, AuditEvent, Candidate, Criterion, HumanDecision, Job,
                                 Resume, ScreeningRun, User)
from app.graph.workflow import build_workflow
from app.services import audit
from app.services.communication import draft_candidate_email, extract_email
from app.services.links import extract_links

router = APIRouter(tags=["screenings"])

DECISIONS = {"shortlist", "reject", "interview", "hold"}

STAGES = [
    ("screening", "Screening"),
    ("awaiting_review", "Awaiting review"),
    ("manual_review", "Needs attention"),
    ("assessment", "Assessment given"),
    ("shortlist", "Shortlist for next round"),
    ("interview", "Interview"),
    ("hold", "On hold"),
    ("reject", "Rejected"),
]
STAGE_LABELS = dict(STAGES)
ALL_ROLES = ["recruiter", "hiring_manager", "compliance", "system_admin"]


def _stage(run: ScreeningRun) -> str:
    if run.decision:
        return run.decision.final_decision if run.decision.final_decision in (
            "shortlist", "interview", "hold", "reject") else "awaiting_review"
    if run.status in ("created", "processing"):
        return "screening"
    if run.status in ("manual_review", "failed"):
        return "manual_review"
    if run.pipeline_stage == "assessment":
        return "assessment"
    if run.status == "awaiting_review":
        return "awaiting_review"
    return "awaiting_review"


def _audit_visible_to(action: str) -> list[str]:
    """Role-scoped audit visibility.

    Final-decision events are visible to the people accountable for them: the recruiter who
    records the decision, HR Compliance and the System Administrator. Operational events
    (job creation, approvals, uploads, workflow runs) remain visible to every role.
    """
    if action.startswith(("admin.", "audit.")):
        return ["system_admin"]
    if action.startswith(("screening.human_decision", "screening.accept", "screening.override",
                          "screening.hold", "screening.review", "screening.reanalysis",
                          "screening.communication")):
        return ["recruiter", "compliance", "system_admin"]
    return ALL_ROLES


class ScreeningIn(BaseModel):
    job_id: int
    resume_id: int


class ReviewIn(BaseModel):
    action: str = Field(pattern="^(accept|override|request_reanalysis)$")
    final_decision: str | None = None
    rationale: str = Field(min_length=1, max_length=4000)

class AssessmentGivenIn(BaseModel):
    notes: str = Field(min_length=1, max_length=2000)


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _config(run: ScreeningRun) -> dict:
    return {"configurable": {"thread_id": run.graph_thread_id}}


def _evidence_index(run: ScreeningRun) -> dict:
    out = {}
    for block in run.retrieved_evidence or []:
        out[block["criterion_id"]] = block
    return out


def _resume_links(resume: Resume | None) -> list[dict]:
    if not resume:
        return []
    extracted = extract_links(resume.extracted_text)
    seen = {link["url"].lower().rstrip("/") for link in extracted}
    for link in (resume.extra_links or []):
        key = str(link.get("url", "")).lower().rstrip("/")
        if key and key not in seen:
            extracted.append(link)
            seen.add(key)
    return extracted


def _sync(db: Session, run: ScreeningRun, state: dict, interrupted: bool) -> None:
    run.retrieved_evidence = state.get("retrieved_evidence") or run.retrieved_evidence
    run.validation = state.get("validation") or run.validation
    run.ai_recommendation = state.get("ai_recommendation") or run.ai_recommendation
    run.evidence_coverage = (state.get("evidence_coverage") or {}).get("percentage", run.evidence_coverage)
    if state.get("evidence_coverage"):
        run.evidence_coverage_detail = state["evidence_coverage"]
    run.privacy = state.get("privacy") or run.privacy
    run.timings = state.get("timings") or run.timings
    run.errors = state.get("errors") or []
    run.report = state.get("report") or run.report
    run.assessment_history = state.get("assessment_history") or run.assessment_history
    run.reanalysis_count = state.get("reanalysis_count", run.reanalysis_count)
    if state.get("criteria"):
        run.criteria_snapshot = state["criteria"]
    embedding = state.get("embedding_metadata") or {}
    if embedding:
        run.embedding_model = embedding.get("model", run.embedding_model)
    llm = state.get("llm_metadata") or {}
    if llm:
        run.llm_provider = llm.get("provider", run.llm_provider)
        run.llm_model = llm.get("model", run.llm_model)
        run.prompt_version = llm.get("prompt_version", run.prompt_version)
        run.llm_metadata = llm

    workflow_status = state.get("workflow_status", run.status)
    if interrupted:
        # A paused failure is not ordinary review work. Keep it visible as "Needs attention" so
        # the recruiter can inspect the failure and still record an accountable decision.
        run.status = workflow_status if workflow_status in ("manual_review", "failed") else "awaiting_review"
    else:
        run.status = workflow_status

    assessments = state.get("assessments") or []
    if assessments:
        # Re-analysis replaces the current rows; earlier attempts remain in assessment_history.
        db.query(Assessment).filter(Assessment.screening_run_id == run.id).delete()
        db.flush()
        evidence = _evidence_index(run)
        for a in assessments:
            chunk_ids = a.get("evidence_chunk_ids") or []
            cited = [h for h in evidence.get(a["criterion_id"], {}).get("evidence", [])
                     if h["chunk_uid"] in chunk_ids]
            db.add(Assessment(
                screening_run_id=run.id,
                criterion_id=a["criterion_id"],
                criterion_name=next((c["name"] for c in state.get("criteria", [])
                                     if c["id"] == a["criterion_id"]), ""),
                criterion_type=next((c["type"] for c in state.get("criteria", [])
                                     if c["id"] == a["criterion_id"]), ""),
                status=a["status"],
                supporting_text=a.get("supporting_text", ""),
                evidence_chunk_ids=chunk_ids,
                page_refs=sorted({h["page"] for h in cited}),
                section_refs=sorted({h["section"] for h in cited if h.get("section")}),
                confidence=a.get("confidence", 0.0),
                explanation=a.get("explanation", ""),
                missing_or_uncertain=a.get("missing_or_uncertain", False),
                contradictory_evidence=a.get("contradictory_evidence", False),
                validation_flags=[f for f in (run.validation or {}).get("flags", [])
                                  if f.get("criterion_id") == a["criterion_id"]],
            ))
    run.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(run)


def _run_criteria(run: ScreeningRun, job: Job | None) -> list[dict]:
    """Return the immutable criteria used by this run.

    New runs store a snapshot. The fallback supports demo rows created before the snapshot column
    was introduced, but never mixes a newer job version into an older run.
    """
    if run.criteria_snapshot:
        return run.criteria_snapshot
    if job and job.version == run.criteria_version:
        return [
            {"id": c.id, "name": c.name, "type": c.type, "description": c.description,
             "weight": c.weight, "job_version": c.job_version}
            for c in job.criteria
        ]
    return []


def _run_llm_metadata(run: ScreeningRun) -> dict:
    """Return persisted model metadata, including an honest fallback marker when present."""
    if run.llm_metadata:
        return run.llm_metadata
    return {
        "provider": run.llm_provider,
        "model": run.llm_model,
        "prompt_version": run.prompt_version,
        "fallback_used": False,
    }


def _run_detail(run: ScreeningRun, db: Session) -> dict:
    job = db.get(Job, run.job_id)
    resume = db.get(Resume, run.resume_id)
    candidate = db.get(Candidate, resume.candidate_id) if resume else None
    candidate_ref = f"CAND-{resume.candidate_id:03d}" if resume else "CAND-???"
    decision = run.decision
    criteria = _run_criteria(run, job)
    llm_metadata = _run_llm_metadata(run)
    evidence = _evidence_index(run)
    assessments = []
    for a in run.assessments:
        block = evidence.get(a.criterion_id, {})
        hits = {h["chunk_uid"]: h for h in block.get("evidence", [])}
        assessments.append({
            "id": a.id,
            "criterion_id": a.criterion_id,
            "criterion_name": a.criterion_name,
            "criterion_type": a.criterion_type,
            "status": a.status,
            "supporting_text": a.supporting_text,
            "evidence_chunk_ids": a.evidence_chunk_ids,
            "page_refs": a.page_refs,
            "section_refs": a.section_refs,
            "confidence": a.confidence,
            "explanation": a.explanation,
            "missing_or_uncertain": a.missing_or_uncertain,
            "contradictory_evidence": a.contradictory_evidence,
            "validation_flags": a.validation_flags,
            "evidence": [hits[i] for i in a.evidence_chunk_ids if i in hits],
        })
    return {
        "id": run.id,
        "status": run.status,
        "pipeline_stage": run.pipeline_stage,
        "pipeline_stage_note": run.pipeline_stage_note,
        "stage": _stage(run),
        "stage_label": STAGE_LABELS.get(_stage(run), run.status),
        "job": {
            "id": job.id,
            "title": job.title,
            "criteria_version": run.criteria_version,
            "current_job_version": job.version,
            "approval_status": job.approval_status,
            "criteria": criteria,
        } if job else None,
        "criteria_version": run.criteria_version,
        "criteria_snapshot": criteria,
        "llm_metadata": llm_metadata,
        "candidate_reference": candidate_ref,
        "candidate_label": candidate.display_name if candidate else None,
        "links": _resume_links(resume),
        "candidate_email": extract_email(resume.extracted_text) if resume else "",
        "resume_id": run.resume_id,
        "resume_filename": resume.original_filename if resume else None,
        "page_count": resume.page_count if resume else None,
        "assessments": assessments,
        "retrieved_evidence": run.retrieved_evidence,
        "validation": run.validation,
        "evidence_coverage": {
            "percentage": run.evidence_coverage,
            **(run.evidence_coverage_detail or {}),
        },
        "ai_recommendation": run.ai_recommendation,
        "candidate_summary": (run.report or {}).get("candidate_summary")
        or (run.ai_recommendation or {}).get("model_conclusion", ""),
        "privacy": run.privacy,
        "timings": run.timings,
        "errors": run.errors,
        "reanalysis_count": run.reanalysis_count,
        "configuration": {
            "embedding_model": run.embedding_model,
            "llm_provider": run.llm_provider,
            "llm_model": run.llm_model,
            "prompt_version": run.prompt_version,
            "top_k": run.top_k,
            "retrieval_candidate_k": run.retrieval_candidate_k,
            "fallback_used": bool(llm_metadata.get("fallback_used")),
        },
        "human_decision": {
            "action": decision.action,
            "final_decision": decision.final_decision,
            "rationale": decision.rationale,
            "reviewer_id": decision.reviewer_id,
            "original_recommendation": decision.original_recommendation,
            "created_at": decision.created_at.isoformat() if decision.created_at else None,
            "is_override": decision.action == "override",
        } if decision else None,
        "report_available": run.report is not None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


@router.post("/screenings", status_code=201)
def start_screening(
    payload: ScreeningIn,
    user: User = Depends(require_roles("recruiter", "hiring_manager")),
    db: Session = Depends(get_db),
):
    job = db.get(Job, payload.job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    if job.approval_status != "approved":
        raise _err(409, "criteria_not_approved",
                   "Screening cannot start until a hiring manager approves the criteria.")
    resume = db.get(Resume, payload.resume_id)
    if not resume:
        raise _err(404, "resume_not_found", "Resume not found.")
    if job.version != max((c.job_version for c in job.criteria), default=job.version):
        raise _err(409, "criteria_version_conflict", "Approved criteria version is stale.")

    run = ScreeningRun(
        job_id=job.id, resume_id=resume.id, criteria_version=job.version,
        status="processing", graph_thread_id=f"scr-{uuid.uuid4().hex}",
        embedding_model=settings.embedding_model,
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        prompt_version=settings.prompt_version, top_k=settings.top_k,
        retrieval_candidate_k=settings.retrieval_candidate_k,
        correlation_id=f"corr-{uuid.uuid4().hex[:12]}",
        timings={}, errors=[],
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    audit.record(db, user=user, action="screening.start", entity_type="screening_run",
                 entity_id=run.id, correlation_id=run.correlation_id,
                 detail={"job_id": job.id, "resume_id": resume.id, "criteria_version": job.version})
    db.commit()

    criteria = [
        {"id": c.id, "name": c.name, "type": c.type, "description": c.description,
         "weight": c.weight, "job_version": c.job_version}
        for c in job.criteria
    ]
    initial_state = {
        "screening_run_id": run.id,
        "correlation_id": run.correlation_id,
        "job": {"id": job.id, "title": job.title, "description": job.description,
                "criteria_version": job.version},
        "criteria": criteria,
        "criteria_version": job.version,
        "resume_id": resume.id,
        "candidate_reference": f"CAND-{resume.candidate_id:03d}",
        "reanalysis_count": 0,
        "timings": {},
        "errors": [],
    }
    graph = build_workflow(db)
    try:
        result = graph.invoke(initial_state, _config(run))
    except Exception as exc:
        run.status = "failed"
        run.errors = [{"code": "workflow_failed", "message": str(exc)}]
        db.commit()
        raise _err(500, "workflow_failed", "The screening workflow failed. See audit logs.")

    snapshot = graph.get_state(_config(run))
    interrupted = bool(snapshot.next)
    state = dict(snapshot.values) if snapshot.values else result
    _sync(db, run, state, interrupted)
    return _run_detail(run, db)


@router.get("/screenings")
def list_screenings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(ScreeningRun).order_by(ScreeningRun.id.desc()).all()
    out = []
    for run in rows:
        job = db.get(Job, run.job_id)
        resume = db.get(Resume, run.resume_id)
        candidate = db.get(Candidate, resume.candidate_id) if resume else None
        out.append({
            "id": run.id,
            "status": run.status,
            "stage": _stage(run),
            "stage_label": STAGE_LABELS.get(_stage(run), run.status),
            "job_id": run.job_id,
            "job_title": job.title if job else None,
            "resume_id": run.resume_id,
            "candidate_reference": f"CAND-{resume.candidate_id:03d}" if resume else None,
            "candidate_label": candidate.display_name if candidate else None,
            "links": _resume_links(resume),
            "resume_filename": resume.original_filename if resume else None,
            "criteria_version": run.criteria_version,
            "evidence_coverage": run.evidence_coverage,
            "validation_flags": len((run.validation or {}).get("flags", [])),
            "decision": run.decision.final_decision if run.decision else None,
            "reanalysis_count": run.reanalysis_count,
            "created_at": run.created_at.isoformat() if run.created_at else None,
        })
    return out


@router.get("/screenings/{screening_id}")
def get_screening(screening_id: int, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    return _run_detail(run, db)


@router.post("/screenings/{screening_id}/review")
def review_screening(
    screening_id: int,
    payload: ReviewIn,
    user: User = Depends(require_roles("recruiter", allow_admin=False)),
    db: Session = Depends(get_db),
):
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if run.status not in ("awaiting_review", "manual_review"):
        raise _err(409, "invalid_workflow_state",
                   f"Screening is '{run.status}', not awaiting human review.")
    rationale = payload.rationale.strip()
    if not rationale:
        raise _err(422, "rationale_required", "A non-empty rationale is mandatory.")
    if payload.action in ("accept", "override"):
        if payload.final_decision not in DECISIONS:
            raise _err(422, "invalid_decision",
                       "final_decision must be shortlist, interview, hold or reject.")
        if run.decision:
            raise _err(409, "decision_exists", "A final decision already exists for this run.")
    elif payload.final_decision:
        raise _err(422, "invalid_decision", "Re-analysis requests cannot include a final decision.")

    decision = {
        "action": payload.action,
        "final_decision": payload.final_decision,
        "rationale": rationale,
        "reviewer_id": user.id,
        "reviewer_name": user.name,
        "reviewer_role": user.role,
    }
    graph = build_workflow(db)
    try:
        graph.invoke(Command(resume=decision), _config(run))
    except Exception as exc:
        audit.record(db, user=user, action="screening.review_failed", outcome="error",
                     entity_type="screening_run", entity_id=run.id,
                     correlation_id=run.correlation_id, detail={"error": str(exc)[:200]})
        db.commit()
        raise _err(500, "workflow_resume_failed", "The workflow could not resume.")

    if payload.action in ("accept", "override"):
        recommendation = (run.ai_recommendation or {}).get("code", "no_recommendation")
        db.add(HumanDecision(
            screening_run_id=run.id, reviewer_id=user.id, action=payload.action,
            final_decision=payload.final_decision,
            original_recommendation=recommendation, rationale=rationale,
        ))
        run.pipeline_stage = payload.final_decision
    audit.record(db, user=user, action=f"screening.{payload.action}", entity_type="screening_run",
                 entity_id=run.id, correlation_id=run.correlation_id,
                 detail={"final_decision": payload.final_decision,
                         "is_override": payload.action == "override"})
    db.commit()
    snapshot = graph.get_state(_config(run))
    interrupted = bool(snapshot.next)
    state = dict(snapshot.values) if snapshot.values else {}
    _sync(db, run, state, interrupted)
    db.refresh(run)
    return _run_detail(run, db)


@router.post("/screenings/{screening_id}/assessment")
def record_assessment_given(
    screening_id: int,
    payload: AssessmentGivenIn,
    user: User = Depends(require_roles("recruiter", "hiring_manager")),
    db: Session = Depends(get_db),
):
    """Record an assessment step completed outside FairHire; this does not send a test."""
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if run.status != "awaiting_review" or not run.assessments:
        raise _err(409, "assessment_stage_unavailable",
                   "A completed evidence review is required before recording an assessment.")
    if run.pipeline_stage == "assessment":
        raise _err(409, "assessment_already_recorded",
                   "An assessment has already been recorded for this screening.")
    notes = payload.notes.strip()
    if not notes:
        raise _err(422, "assessment_details_required",
                   "Describe the assessment that was given.")
    run.pipeline_stage = "assessment"
    run.pipeline_stage_note = notes
    audit.record(
        db, user=user, action="screening.assessment_given", entity_type="screening_run",
        entity_id=run.id, correlation_id=run.correlation_id,
        detail={"notes": notes},
    )
    db.commit()
    db.refresh(run)
    return _run_detail(run, db)


class CommunicationDraftIn(BaseModel):
    recipient: str = Field(min_length=3, max_length=200)
    note: str = Field(default="", max_length=1000)


class CommunicationPrepareIn(CommunicationDraftIn):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    prepared_confirmed: bool = False


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_recipient(value: str) -> str:
    recipient = value.strip()
    if not _EMAIL.match(recipient):
        raise _err(422, "invalid_recipient", "Enter a valid candidate e-mail address.")
    return recipient


def _draft_email(db: Session, run: ScreeningRun, user: User, recipient: str, note: str) -> dict:
    job = db.get(Job, run.job_id)
    resume = db.get(Resume, run.resume_id)
    candidate = db.get(Candidate, resume.candidate_id) if resume else None
    job_title = job.title if job else "the role"
    decision = run.decision.final_decision if run.decision else ""
    draft = draft_candidate_email(
        job_title=job_title,
        decision=decision,
        candidate_name=candidate.display_name if candidate else "",
        recruiter_name=user.name,
        note=note,
    )
    subject, body = draft["subject"], draft["body"]
    mailto = f"mailto:{recipient}?subject={quote(subject)}&body={quote(body)}"
    return {
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "mailto": mailto,
        "status": "draft_not_sent",
        "source": draft["source"],
        "model": draft.get("model", ""),
    }


@router.post("/screenings/{screening_id}/communication/draft")
def draft_communication(screening_id: int, payload: CommunicationDraftIn,
                        user: User = Depends(require_roles("recruiter", "hiring_manager")),
                        db: Session = Depends(get_db)):
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if not run.decision:
        raise _err(409, "human_decision_required",
                   "Prepare candidate communication only after a human decision is recorded.")
    return _draft_email(db, run, user, _clean_recipient(payload.recipient), payload.note)


@router.post("/screenings/{screening_id}/communication/prepare")
def prepare_communication(screening_id: int, payload: CommunicationPrepareIn,
                          user: User = Depends(require_roles("recruiter", "hiring_manager")),
                          db: Session = Depends(get_db)):
    """Record that an e-mail was prepared for the candidate's mail client. It is NOT sent by the
    backend; the recruiter must review it and send it from their own mail client."""
    if not payload.prepared_confirmed:
        raise _err(422, "confirmation_required",
                   "Explicit confirmation is required before preparing the e-mail.")
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if not run.decision:
        raise _err(409, "human_decision_required",
                   "Prepare candidate communication only after a human decision is recorded.")
    recipient = _clean_recipient(payload.recipient)
    mailto = (f"mailto:{recipient}?subject={quote(payload.subject)}"
              f"&body={quote(payload.body)}")
    audit.record(db, user=user, action="screening.communication_prepared",
                 entity_type="screening_run", entity_id=run.id, correlation_id=run.correlation_id,
                 detail={"recipient": recipient, "subject": payload.subject[:200],
                         "channel": "mailto", "sent": False,
                         "decision": run.decision.final_decision})
    db.commit()
    return {"status": "prepared_not_sent", "sent": False, "recorded": True, "mailto": mailto}


@router.get("/screenings/{screening_id}/report")
def get_report(screening_id: int, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if not run.decision or not run.decision.rationale:
        raise _err(409, "human_decision_required",
                   "A final report cannot be generated before an authorized human decision.")
    if not run.report:
        raise _err(409, "report_not_ready", "The workflow has not generated the report yet.")
    report = dict(run.report)
    if not has_role(user, "system_admin"):
        report.pop("audit_timeline", None)
    return report


@router.get("/jobs/{job_id}/pipeline")
def job_pipeline(job_id: int, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """One job, every candidate, current stage and recorded human decision. Visible to all roles."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    runs = (db.query(ScreeningRun).filter(ScreeningRun.job_id == job.id)
            .order_by(ScreeningRun.created_at.desc()).all())
    candidates = []
    for run in runs:
        resume = db.get(Resume, run.resume_id)
        candidate = db.get(Candidate, resume.candidate_id) if resume else None
        decision = run.decision
        reviewer = db.get(User, decision.reviewer_id) if decision else None
        stage = _stage(run)
        candidates.append({
            "screening_id": run.id,
            "candidate_reference": f"CAND-{resume.candidate_id:03d}" if resume else None,
            "candidate_label": candidate.display_name if candidate else None,
            "resume_filename": resume.original_filename if resume else None,
            "resume_id": run.resume_id,
            "links": _resume_links(resume),
            "status": run.status,
            "stage": stage,
            "stage_label": STAGE_LABELS.get(stage, run.status),
            "evidence_coverage": run.evidence_coverage,
            "validation_flags": len((run.validation or {}).get("flags", [])),
            "validation_fatal": bool((run.validation or {}).get("fatal")),
            "decision": decision.final_decision if decision else None,
            "decision_action": decision.action if decision else None,
            "decision_rationale": decision.rationale if decision else None,
            "pipeline_stage_note": run.pipeline_stage_note,
            "reviewer_name": reviewer.name if reviewer else None,
            "reanalysis_count": run.reanalysis_count,
            "report_available": run.report is not None,
            "created_at": run.created_at.isoformat() if run.created_at else None,
        })
    counts = Counter(c["stage"] for c in candidates)
    return {
        "job": {
            "id": job.id,
            "title": job.title,
            "description": job.description,
            "version": job.version,
            "approval_status": job.approval_status,
            "approved_at": job.approved_at.isoformat() if job.approved_at else None,
            "created_at": job.created_at.isoformat() if job.created_at else None,
        },
        "criteria": [
            {"id": c.id, "name": c.name, "type": c.type, "weight": c.weight,
             "description": c.description}
            for c in job.criteria
        ],
        "stages": [{"key": key, "label": label} for key, label in STAGES],
        "counts": {key: counts.get(key, 0) for key, _ in STAGES},
        "total_candidates": len(candidates),
        "candidates": candidates,
    }


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise _err(422, "invalid_date", f"Invalid date filter: {value}")


def _visible_audit_rows(user: User, db: Session, *, action: str | None = None,
                        actor_role: str | None = None, outcome: str | None = None,
                        entity_type: str | None = None, date_from: str | None = None,
                        date_to: str | None = None, limit: int = 400) -> list[AuditEvent]:
    query = db.query(AuditEvent)
    if action:
        query = query.filter(AuditEvent.action.ilike(f"%{action}%"))
    if actor_role:
        query = query.filter(AuditEvent.actor_role == actor_role)
    if outcome:
        query = query.filter(AuditEvent.outcome == outcome)
    if entity_type:
        query = query.filter(AuditEvent.entity_type == entity_type)
    start, end = _parse_dt(date_from), _parse_dt(date_to)
    if start:
        query = query.filter(AuditEvent.created_at >= start)
    if end:
        query = query.filter(AuditEvent.created_at <= end)
    rows = query.order_by(AuditEvent.id.desc()).limit(limit).all()
    roles = set(user_roles(user))
    return [e for e in rows if roles.intersection(_audit_visible_to(e.action))]


_IST = ZoneInfo("Asia/Kolkata")

_ACTION_LABELS = {
    "job.create": "Job created",
    "job.update": "Job details updated",
    "job.approve": "Criteria approved",
    "job.delete": "Job deleted",
    "job.criteria_revise": "Criteria revised",
    "resume.upload": "Resume uploaded",
    "screening.start": "Screening started",
    "screening.assessment": "AI assessment completed",
    "screening.review": "Human decision recorded",
    "screening.reanalysis": "Re-analysis requested",
    "screening.communication_prepared": "Candidate e-mail prepared (not sent)",
    "screening.report_generated": "Final report generated",
    "screening.assessment_given": "Assessment stage noted",
    "audit.logs_cleared": "Audit history cleared",
    "user.role_update": "User role updated",
}


def _ist(value: datetime | None) -> str:
    if not value:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(_IST).strftime("%d %b %Y, %I:%M:%S %p IST")


def _action_label(action: str) -> str:
    return _ACTION_LABELS.get(action, action.replace(".", " ").replace("_", " ").title())


def _audit_summary(event: AuditEvent) -> str:
    detail = event.detail or {}
    bits = []
    for key in ("title", "filename", "decision", "final_decision", "version", "recipient",
                "subject", "deleted_count", "deleted_runs", "criteria_changed"):
        if key in detail and detail[key] not in (None, "", [], {}):
            bits.append(f"{key.replace('_', ' ')}: {detail[key]}")
    return "; ".join(bits)


@router.get("/audit-logs")
def audit_logs(user: User = Depends(require_roles("system_admin")), db: Session = Depends(get_db),
               action: str | None = None, actor_role: str | None = None,
               outcome: str | None = None, entity_type: str | None = None,
               date_from: str | None = None, date_to: str | None = None,
               limit: int = Query(400, ge=1, le=2000)):
    rows = _visible_audit_rows(user, db, action=action, actor_role=actor_role, outcome=outcome,
                               entity_type=entity_type, date_from=date_from, date_to=date_to,
                               limit=limit)
    actor_ids = {e.actor_id for e in rows if e.actor_id}
    actors = {}
    if actor_ids:
        for u in db.query(User).filter(User.id.in_(actor_ids)).all():
            actors[u.id] = u
    out = []
    for e in rows:
        actor = actors.get(e.actor_id)
        out.append({
            "id": e.id,
            "actor_id": e.actor_id,
            "actor_name": actor.name if actor else ("System" if not e.actor_id else None),
            "actor_role": e.actor_role,
            "action": e.action,
            "action_label": _action_label(e.action),
            "summary": _audit_summary(e),
            "entity_type": e.entity_type,
            "entity_id": e.entity_id,
            "outcome": e.outcome,
            "correlation_id": e.correlation_id,
            "detail": e.detail,
            "visible_to": _audit_visible_to(e.action),
            "created_at": e.created_at.isoformat() if e.created_at else None,
            "created_at_ist": _ist(e.created_at),
        })
    return out


@router.delete("/audit-logs")
def clear_audit_logs(user: User = Depends(require_roles("system_admin")),
                     db: Session = Depends(get_db)):
    deleted_count = db.query(AuditEvent).count()
    db.query(AuditEvent).delete(synchronize_session=False)
    audit.record(
        db, user=user, action="audit.logs_cleared", entity_type="audit_log",
        detail={"deleted_count": deleted_count},
    )
    db.commit()
    return {"deleted_count": deleted_count}


@router.get("/audit-logs/export")
def export_audit_logs(user: User = Depends(get_current_user), db: Session = Depends(get_db),
                      action: str | None = None, actor_role: str | None = None,
                      outcome: str | None = None, entity_type: str | None = None,
                      date_from: str | None = None, date_to: str | None = None,
                      mine: bool = False):
    """CSV export of the events this role is allowed to see.

    `mine=true` limits the file to the signed-in user's own timestamped actions, which is how
    non-admin roles get a portable record without opening the full audit page.
    """
    rows = _visible_audit_rows(user, db, action=action, actor_role=actor_role, outcome=outcome,
                               entity_type=entity_type, date_from=date_from, date_to=date_to,
                               limit=5000)
    if mine or not has_role(user, "system_admin"):
        rows = [e for e in rows if e.actor_id == user.id]
    actor_ids = {e.actor_id for e in rows if e.actor_id}
    actors = {u.id: u for u in db.query(User).filter(User.id.in_(actor_ids)).all()} if actor_ids else {}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    # Human-readable columns only. This export is for hiring/HR review, not debugging internals.
    writer.writerow(["Timestamp (IST)", "Actor", "Role", "Action", "Outcome",
                     "Related item", "Summary"])
    for e in rows:
        actor = actors.get(e.actor_id)
        related = f"{e.entity_type} #{e.entity_id}" if e.entity_type else ""
        writer.writerow([
            _ist(e.created_at),
            actor.name if actor else ("System" if not e.actor_id else ""),
            e.actor_role,
            _action_label(e.action),
            e.outcome,
            related,
            _audit_summary(e),
        ])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="fairhire-audit-{stamp}.csv"'},
    )


@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "active_jobs": db.query(Job).filter(Job.status == "active").count(),
        "approved_jobs": db.query(Job).filter(Job.approval_status == "approved").count(),
        "resumes_uploaded": db.query(Resume).count(),
        "screenings_total": db.query(ScreeningRun).count(),
        "awaiting_review": db.query(ScreeningRun).filter(ScreeningRun.status == "awaiting_review").count(),
        "manual_review": db.query(ScreeningRun).filter(ScreeningRun.status == "manual_review").count(),
        "completed": db.query(ScreeningRun).filter(ScreeningRun.status == "completed").count(),
        "human_decisions": db.query(HumanDecision).count(),
    }
