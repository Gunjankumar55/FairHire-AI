"""Screening workflow API: start, inspect, human review, final report, audit and dashboard.

The LangGraph interrupt is real: `POST /screenings` runs until the human_review node pauses, and
`POST /screenings/{id}/review` resumes the same persisted thread with Command(resume=...).
"""
import csv
import io
import json
import logging
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user, has_role, require_roles, user_roles
from app.database.connection import get_db
from app.database.models import (Assessment, AuditEvent, Candidate, CandidateConsent, Criterion,
                                 HRActionRequest, HRCase, HRDocument, HRInterview, HumanDecision, Job,
                                 ManagerReview, OfferLetter, OutboxMessage, Resume, ScreeningRun,
                                 User)
from app.database.versioning import format_version
from app.graph.workflow import build_workflow
from app.responsible_ai.pii import mask_pii
from app.services import audit, mail_delivery
from app.services import scoring
from app.services.assessment import LLMError, get_llm_client, pairwise_evidence_pick
from app.services.communication import (build_calendar_invite, draft_candidate_email,
                                        extract_email)
from app.services.links import extract_links
from app.services.model_usage import record_model_usage
from app.services.workflow_progress import RECRUITER_STEPS, WORKFLOW_NODES, workflow_snapshot

router = APIRouter(tags=["screenings"])
logger = logging.getLogger(__name__)

DECISIONS = {"shortlist", "reject", "interview", "hold", "selected"}

STAGES = [
    ("screening", "Screening"),
    ("awaiting_review", "Awaiting review"),
    ("manual_review", "Needs attention"),
    ("shortlist", "Shortlist for next round"),
    ("interview", "Interview"),
    ("selected", "Selected"),
    ("hold", "On hold"),
    ("reject", "Rejected"),
]
STAGE_LABELS = dict(STAGES)
ALL_ROLES = ["recruiter", "hiring_manager", "hr_operations", "system_admin"]


def _stage(run: ScreeningRun) -> str:
    if run.decision:
        return run.decision.final_decision if run.decision.final_decision in (
            "shortlist", "interview", "selected", "hold", "reject") else "awaiting_review"
    if run.status in ("created", "processing"):
        return "screening"
    if run.status in ("manual_review", "failed"):
        return "manual_review"
    if run.status == "awaiting_review":
        return "awaiting_review"
    return "awaiting_review"


def _audit_visible_to(action: str) -> list[str]:
    """Role-scoped audit visibility.

    Final-decision events are visible to the people accountable for them: the recruiter who
    records the decision, HR Operations and the System Administrator. Operational events
    (job creation, approvals, uploads, workflow runs) remain visible to every role.
    """
    if action.startswith(("admin.", "audit.")):
        return ["system_admin"]
    if action.startswith(("screening.human_decision", "screening.accept", "screening.override",
                          "screening.hold", "screening.review", "screening.reanalysis",
                          "screening.communication")):
        return ["recruiter", "hr_operations", "system_admin"]
    return ALL_ROLES


class ScreeningIn(BaseModel):
    job_id: int
    resume_id: int


class ReviewIn(BaseModel):
    action: str | None = Field(default=None, pattern="^(accept|override|request_reanalysis)$")
    final_decision: str | None = None
    rationale: str = Field(min_length=1, max_length=4000)


class DecisionUpdateIn(BaseModel):
    final_decision: str = Field(pattern="^(shortlist|reject|interview|hold|selected)$")
    rationale: str = Field(min_length=1, max_length=4000)


def _decision_action(recommendation: str | None, final_decision: str) -> str:
    if recommendation == "supports_progress" and final_decision in (
        "shortlist", "interview", "selected"
    ):
        return "accept"
    return "override"


def _advisory_code(recommendation: dict | None) -> str:
    if scoring.has_substantive_recommendation(recommendation):
        return str(recommendation["code"])
    return scoring.incomplete_assessment_advisory()["code"]


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _config(run: ScreeningRun) -> dict:
    return {"configurable": {"thread_id": run.graph_thread_id}}


def _update_pipeline_checkpoint(
    db: Session,
    user: User,
    run: ScreeningRun,
    stage: str,
    action: str,
    detail: dict | None = None,
) -> None:
    try:
        build_workflow(db).update_state(_config(run), {"pipeline_stage": stage})
    except Exception as exc:
        logger.exception("Could not update workflow state for %s on run %s", action, run.id)
        db.rollback()
        audit.record(
            db, user=user, action=f"{action}_failed", outcome="error",
            entity_type="screening_run", entity_id=run.id,
            correlation_id=run.correlation_id,
            detail={**(detail or {}), "error": type(exc).__name__},
        )
        db.commit()
        raise _err(
            503, "workflow_state_update_failed",
            "The change was not saved because the workflow state could not be updated.",
        ) from exc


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
    if "ai_recommendation" in state:
        run.ai_recommendation = state.get("ai_recommendation") or None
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
    if (
        state.get("errors")
        or run.status in ("manual_review", "failed")
        or not scoring.has_substantive_recommendation(run.ai_recommendation)
    ):
        run.ai_recommendation = scoring.incomplete_assessment_advisory()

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
        return [
            {
                **criterion,
                "job_version": format_version(
                    criterion.get("job_version", run.criteria_version)
                ),
            }
            for criterion in run.criteria_snapshot
        ]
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


def _candidate_label(candidate: Candidate | None, hr_case: HRCase | None) -> str | None:
    if hr_case and hr_case.applicant_name.strip():
        return hr_case.applicant_name
    return candidate.display_name if candidate else None


def _run_detail(run: ScreeningRun, db: Session) -> dict:
    job = db.get(Job, run.job_id)
    resume = db.get(Resume, run.resume_id)
    candidate = db.get(Candidate, resume.candidate_id) if resume else None
    candidate_ref = f"CAND-{resume.candidate_id:03d}" if resume else "CAND-???"
    decision = run.decision
    criteria = _run_criteria(run, job)
    llm_metadata = _run_llm_metadata(run)
    recommendation = run.ai_recommendation
    failed_assessment = (
        run.status in ("manual_review", "failed")
        or (run.report or {}).get("run_type") == "manual_review_of_failed_run"
    )
    if failed_assessment or not scoring.has_substantive_recommendation(recommendation):
        recommendation = scoring.incomplete_assessment_advisory()
    elif run.validation is not None and run.evidence_coverage_detail:
        recommendation = scoring.recommend(
            {
                "percentage": run.evidence_coverage,
                **run.evidence_coverage_detail,
            },
            run.validation,
            (recommendation or {}).get("model_conclusion", ""),
        )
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
        "application_status": run.hr_case.application_status if run.hr_case else "screening",
        "hr_case_id": run.hr_case.id if run.hr_case else None,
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
        "candidate_label": _candidate_label(candidate, run.hr_case),
        "links": _resume_links(resume),
        "candidate_email": (
            (run.hr_case.applicant_email if run.hr_case and run.hr_case.applicant_email else "")
            or (extract_email(resume.extracted_text) if resume else "")
        ),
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
        "ai_recommendation": recommendation,
        "candidate_summary": (run.report or {}).get("candidate_summary")
        or (recommendation or {}).get("model_conclusion", ""),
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
            "original_recommendation": (
                _advisory_code(recommendation)
                if decision.original_recommendation in ("no_recommendation", "manual_review_required")
                else decision.original_recommendation
            ),
            "created_at": decision.created_at.isoformat() if decision.created_at else None,
            "is_override": decision.action == "override",
        } if decision else None,
        "report_available": run.report is not None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


@router.post("/screenings", status_code=201)
def start_screening(
    payload: ScreeningIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(Job, payload.job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    if job.status == "closed":
        raise _err(409, "job_closed", "This job is closed. Reopen it before starting new screenings.")
    if job.approval_status != "approved":
        raise _err(409, "criteria_not_approved",
                   "Screening cannot start until a hiring manager approves the criteria.")
    resume = db.get(Resume, payload.resume_id)
    if not resume:
        raise _err(404, "resume_not_found", "Resume not found.")
    if any(c.job_version != job.version for c in job.criteria):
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
    hr_case = (db.query(HRCase)
               .filter(
                   HRCase.job_id == job.id,
                   HRCase.resume_id == resume.id,
                   HRCase.screening_run_id.is_(None),
               )
               .order_by(HRCase.id)
               .first())
    if hr_case is None:
        hr_case = HRCase(job_id=job.id, resume_id=resume.id, application_status="applied")
        db.add(hr_case)
    hr_case.screening_run_id = run.id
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
        if run.hr_case:
            run.hr_case.application_status = "screening"
        db.commit()
        raise _err(500, "workflow_failed", "The screening workflow failed. See audit logs.")

    snapshot = graph.get_state(_config(run))
    interrupted = bool(snapshot.next)
    state = dict(snapshot.values) if snapshot.values else result
    _sync(db, run, state, interrupted)
    if run.hr_case:
        run.hr_case.application_status = "screening"
        db.commit()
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
            "candidate_label": _candidate_label(candidate, run.hr_case),
            "links": _resume_links(resume),
            "resume_filename": resume.original_filename if resume else None,
            "criteria_version": run.criteria_version,
            "evidence_coverage": run.evidence_coverage,
            "validation_flags": len((run.validation or {}).get("flags", [])),
            "decision": run.decision.final_decision if run.decision else None,
            "application_status": run.hr_case.application_status if run.hr_case else "screening",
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


@router.get("/screenings/{screening_id}/progress")
def screening_progress(screening_id: int, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Plain-language progress through the six-step screening workflow.

    This is deliberately presentation-only: it shows friendly step names and the pause point,
    never the technical node names or RAG internals used by the admin monitor.
    """
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")

    try:
        snapshot = workflow_snapshot(run, build_workflow(db))
        node_rows = snapshot["nodes"]
        paused = snapshot["paused"]
        current_node = snapshot["current_node"]
    except Exception:
        # A missing checkpoint should not hide the run; fall back to the persisted status.
        paused = run.status in ("awaiting_review", "manual_review", "failed")
        current_node = "human_review" if paused else None
        node_rows = []
        for index, meta in enumerate(WORKFLOW_NODES):
            if run.status == "completed":
                status = "completed"
            elif paused and index < 4:
                status = "completed"
            elif paused and index == 4:
                status = "paused"
            else:
                status = "pending"
            node_rows.append({**meta, "status": status})

    steps = []
    for node in node_rows:
        friendly = RECRUITER_STEPS[node["name"]]
        status = {
            "completed": "done",
            "paused": "paused",
            "running": "current",
            "skipped": "skipped",
            "pending": "upcoming",
        }.get(node["status"], "upcoming")
        steps.append({
            "key": node["name"],
            "label": friendly["label"],
            "description": friendly["description"],
            "status": status,
            "at": node.get("finished_at") or node.get("started_at"),
        })

    done = sum(step["status"] == "done" for step in steps)
    current = next((step for step in steps if step["status"] in ("paused", "current")), None)
    if run.status == "completed":
        message = "Screening complete. The report is ready."
    elif current and current["status"] == "paused":
        message = "Screening paused for your decision. Review the evidence and record the next step."
    elif current:
        message = f"Step {steps.index(current) + 1} of {len(steps)} is running: {current['label']}."
    else:
        message = "Screening is queued."

    return {
        "screening_id": run.id,
        "status": run.status,
        "paused": paused,
        "current_step": current["key"] if current else None,
        "completed_steps": done,
        "total_steps": len(steps),
        "message": message,
        "steps": steps,
    }


@router.delete("/screenings/{screening_id}", status_code=204)
def delete_candidate(
    screening_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove one candidate application from a job.

    The screening run, its decision, evidence assessments and HR coordination records are
    deleted. The source resume stays in the candidate library so it can be used for another job.
    """
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if run.status in ("created", "processing"):
        raise _err(409, "screening_in_progress",
                   "This screening is still running. Wait for it to finish before deleting the candidate.")
    resume = db.get(Resume, run.resume_id)
    candidate = db.get(Candidate, resume.candidate_id) if resume else None
    case = run.hr_case

    if case:
        offer_ids = [
            row[0] for row in db.query(OfferLetter.id)
            .filter(OfferLetter.hr_case_id == case.id).all()
        ]
        if offer_ids:
            db.query(OutboxMessage).filter(
                OutboxMessage.offer_letter_id.in_(offer_ids)
            ).delete(synchronize_session=False)
            db.query(OfferLetter).filter(OfferLetter.id.in_(offer_ids)).delete(
                synchronize_session=False
            )
        db.query(OutboxMessage).filter(OutboxMessage.hr_case_id == case.id).delete(
            synchronize_session=False
        )
        db.query(HRActionRequest).filter(HRActionRequest.hr_case_id == case.id).delete(
            synchronize_session=False
        )
        db.query(HRDocument).filter(HRDocument.hr_case_id == case.id).delete(
            synchronize_session=False
        )
        db.query(HRInterview).filter(HRInterview.hr_case_id == case.id).delete(
            synchronize_session=False
        )
        db.query(CandidateConsent).filter(
            CandidateConsent.hr_case_id == case.id
        ).delete(synchronize_session=False)
        db.query(HRCase).filter(HRCase.id == case.id).delete(synchronize_session=False)

    db.query(OutboxMessage).filter(OutboxMessage.screening_run_id == run.id).delete(
        synchronize_session=False
    )
    db.query(HRActionRequest).filter(
        HRActionRequest.screening_run_id == run.id
    ).delete(synchronize_session=False)
    db.query(ManagerReview).filter(ManagerReview.screening_run_id == run.id).delete(
        synchronize_session=False
    )
    db.query(Assessment).filter(Assessment.screening_run_id == run.id).delete(
        synchronize_session=False
    )
    db.query(HumanDecision).filter(HumanDecision.screening_run_id == run.id).delete(
        synchronize_session=False
    )
    job_id, criteria_version = run.job_id, run.criteria_version
    had_decision = run.decision is not None
    db.query(ScreeningRun).filter(ScreeningRun.id == run.id).delete(
        synchronize_session=False
    )
    audit.record(
        db, user=user, action="screening.candidate_deleted",
        entity_type="screening_run", entity_id=screening_id,
        detail={
            "job_id": job_id,
            "resume_id": resume.id if resume else None,
            "candidate": (candidate.display_name if candidate else
                          (resume.original_filename if resume else None)),
            "criteria_version": criteria_version,
            "had_decision": had_decision,
        },
    )
    db.commit()
    return None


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
    action = payload.action
    if action is None and payload.final_decision is not None:
        if payload.final_decision not in DECISIONS:
            raise _err(422, "invalid_decision",
                       "final_decision must be shortlist, interview, selected, hold or reject.")
        action = _decision_action(_advisory_code(run.ai_recommendation), payload.final_decision)
    if action is None:
        raise _err(422, "review_action_required",
                   "An action is required when no final decision is provided.")
    if action in ("accept", "override"):
        if payload.final_decision not in DECISIONS:
            raise _err(422, "invalid_decision",
                       "final_decision must be shortlist, interview, selected, hold or reject.")
        if run.decision:
            raise _err(409, "decision_exists", "A final decision already exists for this run.")
    elif payload.final_decision:
        raise _err(422, "invalid_decision", "Re-analysis requests cannot include a final decision.")

    decision = {
        "action": action,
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

    if action in ("accept", "override"):
        recommendation = _advisory_code(run.ai_recommendation)
        db.add(HumanDecision(
            screening_run_id=run.id, reviewer_id=user.id, action=action,
            final_decision=payload.final_decision,
            original_recommendation=recommendation, rationale=rationale,
        ))
        run.pipeline_stage = payload.final_decision
        if run.hr_case:
            status_by_decision = {
                "shortlist": "shortlisted",
                "interview": "interview",
                "selected": "selected",
                "hold": "on_hold",
                "reject": "rejected",
            }
            run.hr_case.application_status = status_by_decision[payload.final_decision]
            if payload.final_decision == "selected":
                existing_documents = {
                    document.document_type for document in run.hr_case.documents
                }
                for document_type, label in (
                    ("pan", "PAN"),
                    ("aadhaar", "Aadhaar"),
                    ("education", "Educational certificates"),
                    ("experience", "Experience letters"),
                ):
                    if document_type not in existing_documents:
                        run.hr_case.documents.append(HRDocument(
                            document_type=document_type, label=label, status="pending"
                        ))
    audit.record(db, user=user, action=f"screening.{action}", entity_type="screening_run",
                 entity_id=run.id, correlation_id=run.correlation_id,
                 detail={"final_decision": payload.final_decision,
                         "is_override": action == "override"})
    db.commit()
    snapshot = graph.get_state(_config(run))
    interrupted = bool(snapshot.next)
    state = dict(snapshot.values) if snapshot.values else {}
    _sync(db, run, state, interrupted)
    db.refresh(run)
    return _run_detail(run, db)


@router.put("/screenings/{screening_id}/decision")
def update_human_decision(
    screening_id: int,
    payload: DecisionUpdateIn,
    user: User = Depends(require_roles("recruiter", allow_admin=False)),
    db: Session = Depends(get_db),
):
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if not run.decision:
        raise _err(409, "human_decision_required", "Record a human decision before editing it.")
    rationale = payload.rationale.strip()
    if not rationale:
        raise _err(422, "rationale_required", "A non-empty rationale is mandatory.")

    decision = run.decision
    previous_decision = decision.final_decision
    decision.final_decision = payload.final_decision
    decision.rationale = rationale
    decision.reviewer_id = user.id
    decision.created_at = datetime.now(timezone.utc)
    decision.action = _decision_action(
        decision.original_recommendation, payload.final_decision
    )
    run.pipeline_stage = payload.final_decision

    status_by_decision = {
        "shortlist": "shortlisted",
        "interview": "interview",
        "selected": "selected",
        "hold": "on_hold",
        "reject": "rejected",
    }
    if run.hr_case:
        run.hr_case.application_status = status_by_decision[payload.final_decision]
        if payload.final_decision == "selected":
            existing_documents = {document.document_type for document in run.hr_case.documents}
            for document_type, label in (
                ("pan", "PAN"),
                ("aadhaar", "Aadhaar"),
                ("education", "Educational certificates"),
                ("experience", "Experience letters"),
            ):
                if document_type not in existing_documents:
                    run.hr_case.documents.append(HRDocument(
                        document_type=document_type, label=label, status="pending"
                    ))

    db.flush()
    _update_pipeline_checkpoint(
        db, user, run, payload.final_decision,
        "screening.human_decision_edit",
        {"final_decision": payload.final_decision},
    )
    audit.record(
        db,
        user=user,
        action="screening.human_decision_edited",
        entity_type="screening_run",
        entity_id=run.id,
        correlation_id=run.correlation_id,
        detail={
            "previous_decision": previous_decision,
            "final_decision": payload.final_decision,
        },
    )
    db.commit()
    db.refresh(run)
    return _run_detail(run, db)


class CommunicationDraftIn(BaseModel):
    recipient: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=1000)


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
        candidate_name=(
            run.hr_case.applicant_name.strip()
            if run.hr_case and run.hr_case.applicant_name.strip()
            else (candidate.display_name if candidate else "")
        ),
        recruiter_name=user.name,
        note=note,
    )
    record_model_usage(
        db,
        provider="google",
        model=draft.get("model", ""),
        operation="candidate_communication",
        usage=draft.get("usage"),
        screening_run_id=run.id,
    )
    subject, body = draft["subject"], draft["body"]
    calendar = None
    if decision == "interview":
        start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
            hour=4, minute=30, second=0, microsecond=0  # 10:00 IST
        )
        calendar = {
            "title": f"Interview - {job_title}",
            "start": start.isoformat(),
            "duration_minutes": 30,
            "ics": build_calendar_invite(
                f"Interview - {job_title}", start.isoformat(), 30, recipient,
                f"Interview for {job_title}. Details shared by the recruitment team.",
            ),
        }
    return {
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "status": "draft_not_sent",
        "decision": decision,
        "rationale": run.decision.rationale if run.decision else "",
        "calendar": calendar,
        "delivery_mode": mail_delivery.delivery_mode(),
    }


@router.post("/screenings/{screening_id}/communication/draft")
def draft_communication(screening_id: int, payload: CommunicationDraftIn,
                        user: User = Depends(require_roles("recruiter", "hiring_manager",
                                                          "hr_operations")),
                        db: Session = Depends(get_db)):
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if not run.decision:
        raise _err(409, "human_decision_required",
                   "Prepare candidate communication only after a human decision is recorded.")
    raw = payload.recipient.strip()
    if raw:
        recipient = _clean_recipient(raw)
    else:
        # Prefer the address the candidate submitted on the job application form. The resume text
        # is only a fallback, and every draft stays editable before sending.
        resume = db.get(Resume, run.resume_id)
        recipient = (
            (run.hr_case.applicant_email if run.hr_case else "")
            or (extract_email(resume.extracted_text) if resume else "")
        )
    return _draft_email(db, run, user, recipient, payload.note)


class CommunicationSendIn(BaseModel):
    recipient: str = Field(min_length=3, max_length=200)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    confirmed: bool = False


def _outbox_payload(message: OutboxMessage) -> dict:
    return {
        "id": message.id,
        "kind": message.kind,
        "recipient": message.recipient,
        "subject": message.subject,
        "body": message.body,
        "status": message.status,
        "delivery_mode": message.delivery_mode,
        "created_at": message.created_at.isoformat() if message.created_at else None,
    }


@router.post("/screenings/{screening_id}/communication/send")
def send_communication(screening_id: int, payload: CommunicationSendIn,
                       user: User = Depends(require_roles("recruiter", "hiring_manager",
                                                         "hr_operations")),
                       db: Session = Depends(get_db)):
    """Deliver the reviewed candidate e-mail through SMTP, or clearly record a simulation."""
    if not payload.confirmed:
        raise _err(422, "confirmation_required",
                   "Review the message and confirm before sending it.")
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if not run.decision:
        raise _err(409, "human_decision_required",
                   "Record the human decision before contacting the candidate.")
    recipient = _clean_recipient(payload.recipient)
    try:
        delivery = mail_delivery.deliver_email(recipient, payload.subject, payload.body)
    except ValueError as exc:
        raise _err(422, "invalid_email_header", str(exc))
    except mail_delivery.EmailDeliveryError as exc:
        raise _err(502, "email_delivery_failed", str(exc))
    message = OutboxMessage(
        hr_case_id=run.hr_case.id if run.hr_case else None,
        screening_run_id=run.id,
        kind="decision",
        recipient=recipient,
        subject=payload.subject.strip(),
        body=payload.body,
        status="SENT_TO_CANDIDATE" if delivery["delivery_mode"] == "smtp" else "SIMULATED",
        delivery_mode=delivery["delivery_mode"],
        created_by=user.id,
    )
    db.add(message)
    audit.record(db, user=user,
                 action=("screening.communication_sent"
                         if delivery["delivery_mode"] == "smtp"
                         else "screening.communication_simulated"),
                 entity_type="screening_run", entity_id=run.id,
                 correlation_id=run.correlation_id,
                 detail={"recipient": recipient, "subject": payload.subject[:200],
                         "delivery_mode": delivery["delivery_mode"],
                         "decision": run.decision.final_decision})
    db.commit()
    db.refresh(message)
    sent = delivery["delivery_mode"] == "smtp"
    return {"sent": sent, "delivery_mode": delivery["delivery_mode"],
            "message": _outbox_payload(message)}


@router.get("/screenings/{screening_id}/outbox")
def screening_outbox(screening_id: int, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    rows = (db.query(OutboxMessage)
            .filter(OutboxMessage.screening_run_id == run.id)
            .order_by(OutboxMessage.id.desc()).all())
    return [_outbox_payload(row) for row in rows]


class DelegateIn(BaseModel):
    kind: str = Field(pattern="^(schedule_interview|contact_candidate|send_offer|other)$")
    message: str = Field(default="", max_length=1000)
    priority: str = Field(default="normal", pattern="^(normal|high)$")


@router.post("/screenings/{screening_id}/delegate-to-hr")
def delegate_to_hr(screening_id: int, payload: DelegateIn,
                   user: User = Depends(require_roles("recruiter")),
                   db: Session = Depends(get_db)):
    """Hand a candidate follow-up to HR Operations so a busy recruiter can move on."""
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    if not run.hr_case:
        status = run.decision.final_decision if run.decision else "screening"
        status = {
            "shortlist": "shortlisted", "hold": "on_hold", "reject": "rejected",
        }.get(status, status)
        run.hr_case = HRCase(
            screening_run_id=run.id, job_id=run.job_id, resume_id=run.resume_id,
            application_status=status,
        )
        db.add(run.hr_case)
        db.flush()
    task = HRActionRequest(
        hr_case_id=run.hr_case.id, screening_run_id=run.id, kind=payload.kind,
        message=payload.message.strip(), priority=payload.priority,
        requested_by=user.id,
    )
    db.add(task)
    audit.record(db, user=user, action="screening.delegated_to_hr",
                 entity_type="screening_run", entity_id=run.id,
                 correlation_id=run.correlation_id,
                 detail={"kind": payload.kind, "priority": payload.priority})
    db.commit()
    db.refresh(task)
    return {"id": task.id, "kind": task.kind, "priority": task.priority,
            "status": task.status, "message": task.message}


BOARD_COLUMNS = {
    "screened": ("screening", None),
    "human_approved": ("shortlisted", "shortlist"),
    "interview_scheduled": ("interview", "interview"),
    "offer": ("selected", "selected"),
    "rejected": ("rejected", "reject"),
    "on_hold": ("on_hold", "hold"),
}


class BoardMoveIn(BaseModel):
    column: str = Field(
        pattern="^(screened|human_approved|interview_scheduled|offer|rejected|on_hold)$"
    )
    rationale: str = Field(default="", max_length=2000)


@router.post("/screenings/{screening_id}/board-move")
def board_move(screening_id: int, payload: BoardMoveIn,
               user: User = Depends(require_roles("recruiter", allow_admin=False)),
               db: Session = Depends(get_db)):
    """Move a candidate between pipeline stages from the Kanban board.

    The move updates the LangGraph thread state (pipeline_stage), the HR application status and
    records any decision change in the audit trail. The candidate email draft is prepared by the
    action card so it is generated only once.
    """
    run = db.get(ScreeningRun, screening_id)
    if not run:
        raise _err(404, "screening_not_found", "Screening run not found.")
    application_status, decision_value = BOARD_COLUMNS[payload.column]

    if payload.column == "screened":
        if run.decision:
            raise _err(
                409, "decision_already_recorded",
                "Edit the recorded decision from the candidate review page.",
            )
        if run.status not in ("created", "processing", "awaiting_review", "manual_review"):
            raise _err(409, "candidate_not_ready", "This candidate cannot return to screening.")
    elif not run.decision and run.status not in ("awaiting_review", "manual_review"):
        raise _err(
            409, "human_review_required",
            "A candidate must be ready for recruiter review before a decision is recorded.",
        )
    elif run.decision and run.decision.final_decision == decision_value:
        raise _err(409, "candidate_already_in_stage", "The candidate is already at this stage.")

    if not run.hr_case:
        run.hr_case = HRCase(
            screening_run_id=run.id, job_id=run.job_id, resume_id=run.resume_id,
            application_status=application_status,
        )
        db.add(run.hr_case)
        db.flush()

    previous_decision = run.decision.final_decision if run.decision else None
    if decision_value is not None:
        rationale = payload.rationale.strip() or (
            f"Recruiter moved the candidate to {payload.column.replace('_', ' ')} on the "
            "pipeline board."
        )
        if run.decision:
            run.decision.final_decision = decision_value
            run.decision.action = _decision_action(
                run.decision.original_recommendation, decision_value
            )
            run.decision.rationale = rationale
            run.decision.reviewer_id = user.id
            run.decision.created_at = datetime.now(timezone.utc)
        else:
            recommendation = _advisory_code(run.ai_recommendation)
            db.add(HumanDecision(
                screening_run_id=run.id, reviewer_id=user.id,
                action=_decision_action(recommendation, decision_value),
                final_decision=decision_value,
                original_recommendation=recommendation,
                rationale=rationale,
            ))
        run.pipeline_stage = decision_value
        if decision_value == "selected":
            existing = {doc.document_type for doc in run.hr_case.documents}
            for document_type, label in (
                ("pan", "PAN"), ("aadhaar", "Aadhaar"),
                ("education", "Educational certificates"), ("experience", "Experience letters"),
            ):
                if document_type not in existing:
                    run.hr_case.documents.append(HRDocument(
                        document_type=document_type, label=label, status="pending"
                    ))
    else:
        run.pipeline_stage = "screening"

    run.hr_case.application_status = application_status
    run.pipeline_stage = application_status
    task = None
    if payload.column == "interview_scheduled":
        task = (
            db.query(HRActionRequest)
            .filter(
                HRActionRequest.screening_run_id == run.id,
                HRActionRequest.kind == "schedule_interview",
                HRActionRequest.status == "pending",
            )
            .first()
        )
        if not task:
            task = HRActionRequest(
                hr_case_id=run.hr_case.id, screening_run_id=run.id,
                kind="schedule_interview",
                message="Recruiter moved this candidate to Interview scheduled. Please agree a slot "
                        "and send the invitation.",
                priority="high", requested_by=user.id,
            )
            db.add(task)

    db.flush()
    _update_pipeline_checkpoint(
        db, user, run, application_status, "screening.board_move",
        {"column": payload.column},
    )

    if previous_decision and previous_decision != decision_value:
        audit.record(
            db, user=user, action="screening.human_decision_edited",
            entity_type="screening_run", entity_id=run.id,
            correlation_id=run.correlation_id,
            detail={
                "previous_decision": previous_decision,
                "final_decision": decision_value,
                "source": "pipeline_board",
            },
        )
    audit.record(db, user=user, action="screening.board_move", entity_type="screening_run",
                 entity_id=run.id, correlation_id=run.correlation_id,
                 detail={
                     "column": payload.column,
                     "application_status": application_status,
                     "previous_decision": previous_decision,
                     "final_decision": decision_value,
                 })
    db.commit()
    db.refresh(run)
    return {"screening": _run_detail(run, db), "column": payload.column,
            "hr_task": {"id": task.id, "kind": task.kind} if task else None}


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
    report["criteria_version"] = run.criteria_version
    recommendation = run.ai_recommendation
    if (
        report.get("run_type") == "manual_review_of_failed_run"
        or not scoring.has_substantive_recommendation(recommendation)
    ):
        recommendation = scoring.incomplete_assessment_advisory()
    elif run.validation is not None and run.evidence_coverage_detail:
        recommendation = scoring.recommend(
            {
                "percentage": run.evidence_coverage,
                **run.evidence_coverage_detail,
            },
            run.validation,
            (recommendation or {}).get("model_conclusion", ""),
        )
    report["ai_recommendation"] = recommendation
    decision = run.decision
    reviewer = db.get(User, decision.reviewer_id) if decision else None
    report["human_decision"] = {
        **(report.get("human_decision") or {}),
        "action": decision.action,
        "final_decision": decision.final_decision,
        "rationale": decision.rationale,
        "reviewer_id": decision.reviewer_id,
        "original_recommendation": (
            _advisory_code(recommendation)
            if decision.original_recommendation in ("no_recommendation", "manual_review_required")
            else decision.original_recommendation
        ),
        "recorded_at": decision.created_at.isoformat() if decision.created_at else None,
    }
    report["reviewer"] = {
        "id": decision.reviewer_id,
        "name": reviewer.name if reviewer else None,
        "role": reviewer.role if reviewer else None,
    }
    report["override"] = decision.action == "override"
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
            "criteria_version": run.criteria_version,
            "candidate_reference": f"CAND-{resume.candidate_id:03d}" if resume else None,
            "candidate_label": _candidate_label(candidate, run.hr_case),
            "resume_filename": resume.original_filename if resume else None,
            "resume_id": run.resume_id,
            "candidate_email": (
                (run.hr_case.applicant_email if run.hr_case and run.hr_case.applicant_email else "")
                or (extract_email(resume.extracted_text) if resume else "")
            ),
            "links": _resume_links(resume),
            "status": run.status,
            "stage": stage,
            "stage_label": STAGE_LABELS.get(stage, run.status),
            "evidence_coverage": run.evidence_coverage,
            "validation_flags": len((run.validation or {}).get("flags", [])),
            "validation_fatal": bool((run.validation or {}).get("fatal")),
            "decision": decision.final_decision if decision else None,
            "application_status": run.hr_case.application_status if run.hr_case else "screening",
            "decision_action": decision.action if decision else None,
            "decision_rationale": decision.rationale if decision else None,
            "reviewer_name": reviewer.name if reviewer else None,
            "reanalysis_count": run.reanalysis_count,
            "report_available": run.report is not None,
            "assessments_available": bool(run.assessments),
            "created_at": run.created_at.isoformat() if run.created_at else None,
        })
    counts = Counter(c["stage"] for c in candidates)
    return {
        "job": {
            "id": job.id,
            "title": job.title,
            "description": job.description,
            "responsibilities": job.responsibilities,
            "required_skills": job.required_skills,
            "preferred_skills": job.preferred_skills,
            "experience_requirements": job.experience_requirements,
            "certifications": job.certifications,
            "status": job.status,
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


def _comparison_candidate(db: Session, run: ScreeningRun, criteria: list[dict]) -> dict:
    detail = _run_detail(run, db)
    resume = db.get(Resume, run.resume_id)
    sections = {
        "education": [],
        "experience": [],
        "skills": [],
        "projects": [],
        "additional": [],
    }
    section_names = {
        "education": "education",
        "experience": "experience",
        "skills": "skills",
        "projects": "projects",
        "certifications": "additional",
        "achievements": "additional",
    }
    for section in (resume.sections or []) if resume else []:
        category = section_names.get(str(section.get("name", "")).lower())
        text = str(section.get("text", "")).strip()
        if category and text:
            sections[category].append({
                "name": section.get("name", category),
                "text": text,
                "pages": section.get("pages") or [],
            })

    assessments = {item["criterion_id"]: item for item in detail["assessments"]}
    criterion_rows = []
    strengths = []
    evidence_gaps = []
    for criterion in criteria:
        assessment = assessments.get(criterion["id"])
        row = {
            "id": criterion["id"],
            "name": criterion["name"],
            "type": criterion.get("type", ""),
            "description": criterion.get("description", ""),
            "status": assessment["status"] if assessment else None,
            "quote": assessment["supporting_text"] if assessment else "",
            "page_refs": assessment["page_refs"] if assessment else [],
            "section_refs": assessment["section_refs"] if assessment else [],
        }
        criterion_rows.append(row)
        if row["status"] in ("Evidenced", "Partially Evidenced") and row["quote"]:
            strengths.append({
                "criterion_name": row["name"],
                "status": row["status"],
                "quote": row["quote"],
                "page_refs": row["page_refs"],
            })
        elif row["status"] == "Not Evidenced":
            evidence_gaps.append(row["name"])

    return {
        "screening_id": run.id,
        "candidate_label": detail["candidate_label"] or "Candidate",
        "candidate_reference": detail["candidate_reference"],
        "resume_filename": detail["resume_filename"],
        "criteria_version": run.criteria_version,
        "criteria": criterion_rows,
        "sections": sections,
        "strengths": strengths,
        "additional_strengths": sections["additional"],
        "evidence_gaps": evidence_gaps,
    }


def _comparison_summary_payload(candidates: list[dict]) -> list[dict]:
    return [
        {
            "candidate_reference": candidate["candidate_reference"],
            "criteria": [
                {
                    "name": item["name"],
                    "type": item["type"],
                    "status": item["status"],
                    "supporting_quote": mask_pii(item["quote"]).text[:500] if item["quote"] else "",
                }
                for item in candidate["criteria"]
            ],
            "resume_strengths": [
                {
                    "section": item["name"],
                    "text": mask_pii(item["text"]).text[:500],
                }
                for item in candidate["additional_strengths"][:3]
            ],
            "evidence_gaps": candidate["evidence_gaps"],
        }
        for candidate in candidates
    ]


@router.get("/jobs/{job_id}/comparison")
def compare_candidates(
    job_id: int,
    screening_ids: list[int] = Query(...),
    user: User = Depends(require_roles("recruiter", "hiring_manager", allow_admin=False)),
    db: Session = Depends(get_db),
):
    if len(screening_ids) != 2 or screening_ids[0] == screening_ids[1]:
        raise _err(422, "invalid_comparison",
                   "Choose exactly two distinct screening runs to compare.")
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")

    runs = [db.get(ScreeningRun, screening_id) for screening_id in screening_ids]
    if any(run is None for run in runs):
        raise _err(404, "screening_not_found", "One or more screening runs were not found.")
    if any(run.job_id != job.id for run in runs):
        raise _err(422, "different_job",
                   "Both candidates must belong to the same selected job.")
    if any(not run.assessments for run in runs):
        raise _err(409, "assessments_unavailable",
                   "Both candidates need completed criterion assessments before comparison.")

    criteria = [_run_criteria(run, job) for run in runs]
    criteria_keys = [
        [(item.get("id"), item.get("name"), item.get("type")) for item in rows]
        for rows in criteria
    ]
    if runs[0].criteria_version != runs[1].criteria_version or criteria_keys[0] != criteria_keys[1]:
        raise _err(409, "criteria_version_mismatch",
                   "Candidates must have assessments from the same approved criteria version.")
    if not criteria[0]:
        raise _err(409, "criteria_unavailable",
                   "The approved criteria used for these assessments are unavailable.")

    candidates = [
        _comparison_candidate(db, run, criteria[0])
        for run in runs
    ]
    summary_payload = _comparison_summary_payload(candidates)
    winner_reference, winner_rationale = pairwise_evidence_pick(summary_payload)
    llm_client = None
    try:
        llm_client = get_llm_client()
        summary = llm_client.summarize_comparison(summary_payload)
        expected_references = {row["candidate_reference"] for row in summary_payload}
        summary_references = [row.candidate_reference for row in summary.candidate_summaries]
        if len(summary_references) != len(expected_references) or set(summary_references) != expected_references:
            raise LLMError("The comparison summary did not contain exactly the requested candidates.")
        if summary.winner_reference is not None and summary.winner_reference not in expected_references:
            raise LLMError("The comparison summary selected a candidate outside the requested pair.")
        if summary.winner_reference is not None and not summary.winner_rationale.strip():
            raise LLMError("The comparison summary did not explain its evidence-based pick.")
        ai_summary = {
            "status": "available",
            "provider": llm_client.provider,
            "model": llm_client.model,
            "winner_reference": winner_reference,
            "winner_rationale": winner_rationale,
            "candidate_summaries": [
                {
                    "candidate_reference": row.candidate_reference,
                    "key_points": [point.strip()[:240] for point in row.key_points[:4] if point.strip()],
                }
                for row in summary.candidate_summaries
            ],
            "shared_observations": [
                point.strip()[:240]
                for point in summary.shared_observations[:4]
                if point.strip()
            ],
        }
    except LLMError as exc:
        logger.warning("Candidate comparison AI summary unavailable: %s", exc)
        ai_summary = {
            "status": "unavailable",
            "message": "AI summary could not be generated. Saved comparison evidence is still available.",
            "winner_reference": winner_reference,
            "winner_rationale": winner_rationale,
        }
    finally:
        if llm_client:
            record_model_usage(
                db,
                provider=getattr(llm_client, "provider", settings.llm_provider),
                model=getattr(llm_client, "model", settings.llm_model),
                operation="candidate_comparison",
                usage=getattr(llm_client, "usage", None),
            )

    return {
        "job": {
            "id": job.id,
            "title": job.title,
            "criteria_version": runs[0].criteria_version,
        },
        "candidates": candidates,
        "ai_summary": ai_summary,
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
