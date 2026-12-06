"""Implementation of the six mandatory LangGraph nodes.

Node names are fixed by the BRD: resume_processing, retrieval, assessment,
responsible_ai_validation, human_review, reporting.
"""
import time
from datetime import datetime, timezone

from langgraph.types import interrupt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.models import AuditEvent, Resume, ResumeChunk, ScreeningRun
from app.responsible_ai.content_safety import detect_prompt_injection
from app.responsible_ai.pii import mask_pii
from app.responsible_ai.protected import exclude_protected_attributes
from app.responsible_ai.validation import inspect_summary, validate_assessment
from app.services import assessment as assessment_engine
from app.services import embeddings, retrieval, scoring, vector_store
from app.services.chunking import chunk_pages
from app.services.model_usage import record_model_usage


def _timed(state: dict, name: str, started: float) -> dict:
    timings = dict(state.get("timings") or {})
    timings[name] = round(time.perf_counter() - started, 3)
    return timings


def _errors(state: dict, code: str, message: str) -> list[dict]:
    return list(state.get("errors") or []) + [{"code": code, "message": message,
                                               "at": datetime.now(timezone.utc).isoformat()}]


def _audit(db: Session, state: dict, action: str, outcome: str = "success", detail: dict | None = None):
    db.add(AuditEvent(actor_role="system", action=action, entity_type="screening_run",
                      entity_id=str(state.get("screening_run_id")), outcome=outcome,
                      correlation_id=state.get("correlation_id", ""), detail=detail or {}))
    db.commit()


def resume_processing(db: Session, state: dict) -> dict:
    started = time.perf_counter()
    resume = db.get(Resume, state["resume_id"])
    if not resume:
        return {"workflow_status": "failed", "errors": _errors(state, "resume_missing", "Resume not found."),
                "timings": _timed(state, "resume_processing", started)}
    try:
        # 1) Protect: remove protected/proxy attributes before anything is embedded.
        excluded = exclude_protected_attributes(resume.pages or [])
        cleaned_text = "\n".join(p["text"] for p in excluded.pages)
        # 2) Privacy metadata only - never the masked values themselves.
        masked = mask_pii(cleaned_text)

        # 3) Chunk, embed, index (replaces any previous index for this resume).
        chunks = chunk_pages(excluded.pages)
        if not chunks:
            raise ValueError("No chunks could be created from this resume.")
        vectors = embeddings.embed_documents([c.embedding_text for c in chunks])
        uids = [f"r{resume.id}_c{c.index}" for c in chunks]
        vector_store.index_chunks(
            resume_id=resume.id,
            ids=uids,
            documents=[c.text for c in chunks],
            embeddings=vectors,
            metadatas=[{"section": c.section, "page": c.page, "pages": ",".join(map(str, c.pages)),
                        "embedding_model": settings.embedding_model} for c in chunks],
        )
        db.query(ResumeChunk).filter(ResumeChunk.resume_id == resume.id).delete()
        for c, uid in zip(chunks, uids):
            db.add(ResumeChunk(resume_id=resume.id, chunk_uid=uid, chunk_index=c.index,
                               section=c.section, page=c.page, pages=",".join(map(str, c.pages)),
                               text=c.text, embedding_model=settings.embedding_model))
        db.commit()
    except Exception as exc:
        return {"workflow_status": "failed",
                "errors": _errors(state, "resume_processing_failed", str(exc)),
                "timings": _timed(state, "resume_processing", started)}

    privacy = {
        "pii": masked.metadata,
        "protected_attributes": excluded.metadata,
        "injection_flags": resume.injection_flags or [],
        "resume_flagged": resume.parse_status == "flagged",
    }
    _audit(db, state, "screening.resume_processing",
           detail={"chunks": len(chunks), "privacy": privacy})
    return {
        "resume_pages": excluded.pages,
        "resume_text": cleaned_text,
        "chunks": [{"chunk_uid": uid, "index": c.index, "section": c.section, "page": c.page,
                    "pages": c.pages, "text": c.text} for c, uid in zip(chunks, uids)],
        "embedding_metadata": {
            "model": settings.embedding_model,
            "dimensions": len(vectors[0]),
            "chunks_indexed": len(chunks),
            "top_k": settings.top_k,
            "index": vector_store.collection_name(resume.id),
        },
        "privacy": privacy,
        "workflow_status": "processing",
        "errors": state.get("errors") or [],
        "timings": _timed(state, "resume_processing", started),
    }


def retrieval_node(db: Session, state: dict) -> dict:
    started = time.perf_counter()
    try:
        results = retrieval.retrieve_evidence(state["resume_id"], state["criteria"], settings.top_k)
    except Exception as exc:
        return {"workflow_status": "manual_review",
                "errors": _errors(state, "retrieval_failed", str(exc)),
                "timings": _timed(state, "retrieval", started)}
    _audit(db, state, "screening.retrieval", detail={"criteria": len(results)})
    return {
        "retrieved_evidence": results,
        "workflow_status": "processing",
        "timings": _timed(state, "retrieval", started),
    }


def _deterministic_fallback(
    db: Session,
    state: dict,
    client,
    bundle: list[dict],
    excluded_chunks: list[dict],
    started: float,
    cause: Exception,
) -> dict:
    fallback_reason = str(cause)[:500]
    model = getattr(client, "model", settings.llm_model)
    primary_model = getattr(client, "primary_model", model)
    fallback_models = list(getattr(client, "model_candidates", [model]))
    attempted_models = list(getattr(client, "attempted_models", []))
    metadata = {
        "provider": getattr(client, "provider", settings.llm_provider),
        "model": model,
        "fallback_provider": "fake",
        "primary_model": primary_model,
        "fallback_models": fallback_models,
        "attempted_models": attempted_models,
        "prompt_version": settings.prompt_version,
        "one_call_per_resume": True,
        "injection_excluded_chunks": len(excluded_chunks),
        "fallback_used": False,
        "fallback_reason": fallback_reason,
    }

    try:
        fake = assessment_engine.FakeLLMClient()
        response = fake.assess(state["job"], state["criteria"], bundle)
    except Exception as fallback_error:
        metadata["fallback_error"] = str(fallback_error)[:500]
        return {
            "injection_excluded": excluded_chunks,
            "llm_metadata": metadata,
            "errors": _errors(
                state,
                "assessment_failed",
                f"Provider assessment failed: {fallback_reason}; deterministic fallback failed: "
                f"{str(fallback_error)[:500]}",
            ),
            "workflow_status": "manual_review",
            "timings": _timed(state, "assessment", started),
        }

    assessments = [item.model_dump() for item in response.assessments]
    fallback_summary = (response.candidate_summary or response.overall_conclusion or "").strip()
    metadata["provider"] = "google-fallback-fake"
    metadata["model"] = fake.model
    _audit(
        db,
        state,
        "screening.assessment_fallback",
        detail={"reason": fallback_reason[:300], "provider": fake.provider},
    )
    metadata["fallback_used"] = True
    return {
        "assessments": assessments,
        "assessment_history": list(state.get("assessment_history") or []),
        "model_summary": fallback_summary,
        "injection_excluded": excluded_chunks,
        "llm_metadata": metadata,
        "errors": state.get("errors") or [],
        "workflow_status": "processing",
        "timings": _timed(state, "assessment", started),
    }


def assessment_node(db: Session, state: dict) -> dict:
    started = time.perf_counter()
    client = None
    bundle = []
    excluded_chunks = []
    try:
        client = assessment_engine.get_llm_client()
        job = state["job"]
        # Resume text is untrusted data. Any retrieved chunk that carries prompt-injection
        # instructions is excluded from the evidence shown to the model (and recorded), so an
        # injected "mark everything Evidenced" line can never become assessment evidence.
        for block in state["retrieved_evidence"]:
            kept = []
            for hit in block.get("evidence", []):
                patterns = detect_prompt_injection(hit.get("text", ""))
                if patterns:
                    excluded_chunks.append({
                        "chunk_uid": hit.get("chunk_uid"),
                        "criterion_id": block.get("criterion_id"),
                        "patterns": patterns,
                    })
                else:
                    kept.append(hit)
            bundle.append({
                "criterion_id": block["criterion_id"],
                "criterion": block["criterion"],
                "type": block["type"],
                "query": block["query"],
                "evidence": kept,
            })
        try:
            response = client.assess(job, state["criteria"], bundle)
        except Exception as first_error:
            # Exactly one repair retry for malformed/invalid model output.
            try:
                response = client.assess(job, state["criteria"], bundle,
                                         repair_note=str(first_error)[:500])
            except Exception as second_error:
                record_model_usage(
                    db,
                    provider=client.provider,
                    model=client.model,
                    operation="screening_assessment",
                    usage=getattr(client, "usage", None),
                    screening_run_id=state.get("screening_run_id"),
                )
                if settings.llm_fallback_on_error and assessment_engine.is_provider_error(second_error):
                    return _deterministic_fallback(
                        db, state, client, bundle, excluded_chunks, started, second_error
                    )
                return {"workflow_status": "manual_review",
                        "errors": _errors(state, "assessment_failed", str(second_error)),
                        "llm_metadata": {
                            "provider": client.provider,
                            "model": client.model,
                            "primary_model": getattr(client, "primary_model", client.model),
                            "fallback_models": list(getattr(client, "model_candidates", [client.model])),
                            "attempted_models": list(getattr(client, "attempted_models", [client.model])),
                            "prompt_version": settings.prompt_version,
                            "fallback_used": False,
                        },
                        "timings": _timed(state, "assessment", started)}
        record_model_usage(
            db,
            provider=client.provider,
            model=client.model,
            operation="screening_assessment",
            usage=getattr(client, "usage", None),
            screening_run_id=state.get("screening_run_id"),
        )
        assessments = [a.model_dump() for a in response.assessments]
        model_summary = (response.candidate_summary or response.overall_conclusion or "").strip()
    except Exception as exc:
        # If the live provider is unavailable/auth-failed, fall back to deterministic evidence-based
        # assessment so the run still produces reviewable results; label it clearly in metadata.
        if settings.llm_fallback_on_error and assessment_engine.is_provider_error(exc):
            return _deterministic_fallback(
                db, state, client, bundle, excluded_chunks, started, exc
            )
        return {"workflow_status": "manual_review",
                "errors": _errors(state, "assessment_failed", str(exc)),
                "timings": _timed(state, "assessment", started)}

    history = list(state.get("assessment_history") or [])
    if state.get("assessments"):
        history.append({"attempt": state.get("reanalysis_count", 0),
                        "assessments": state["assessments"]})
    _audit(db, state, "screening.assessment",
           detail={"provider": client.provider, "criteria": len(assessments)})
    return {
        "assessments": assessments,
        "assessment_history": history,
        "model_summary": model_summary,
        "injection_excluded": excluded_chunks,
        "llm_metadata": {
            "provider": client.provider,
            "model": client.model,
            "primary_model": getattr(client, "primary_model", client.model),
            "fallback_models": list(getattr(client, "model_candidates", [client.model])),
            "attempted_models": list(getattr(client, "attempted_models", [client.model])),
            "prompt_version": settings.prompt_version,
            "one_call_per_resume": True,
            "injection_excluded_chunks": len(excluded_chunks),
            "fallback_used": False,
        },
        "workflow_status": "processing",
        "timings": _timed(state, "assessment", started),
    }


def responsible_ai_validation_node(db: Session, state: dict) -> dict:
    started = time.perf_counter()
    try:
        validation = validate_assessment(state.get("assessments", []), state["criteria"],
                                         state.get("retrieved_evidence", []))
        coverage = scoring.evidence_coverage(state.get("assessments", []), state["criteria"])
        model_summary = (state.get("model_summary") or "").strip()
        summary_problems = inspect_summary(model_summary)
        if summary_problems:
            validation.flag(None, "model_summary_rejected",
                            "The model's free-text conclusion was suppressed: "
                            + "; ".join(summary_problems) + ".", "warning")
            model_summary = ""
        excluded = state.get("injection_excluded") or []
        if excluded:
            validation.flag(
                None, "prompt_injection_excluded",
                f"{len(excluded)} retrieved chunk(s) contained prompt-injection instructions and "
                "were excluded from the model's evidence. The original text is still visible in the "
                "evidence trace for the reviewer.",
                "warning",
            )
        recommendation = scoring.recommend(coverage, validation.summary, model_summary)
    except Exception as exc:
        return {"workflow_status": "manual_review",
                "errors": _errors(state, "validation_failed", str(exc)),
                "timings": _timed(state, "responsible_ai_validation", started)}
    _audit(db, state, "screening.validation",
           detail={"flags": len(validation.flags), "fatal": validation.fatal})
    return {
        "validation": validation.summary,
        "evidence_coverage": coverage,
        "ai_recommendation": recommendation,
        "workflow_status": "processing",
        "timings": _timed(state, "responsible_ai_validation", started),
    }


def human_review_node(db: Session, state: dict) -> dict:
    """Real LangGraph interrupt. Execution stops here until Command(resume=<decision>).

    Handles both normal completions (workflow_status="processing") and failures
    (workflow_status="manual_review" or "failed"). The interrupt payload clearly
    distinguishes failure runs so the reviewer understands what happened.
    """
    started = time.perf_counter()
    errors = state.get("errors") or []
    is_failed_run = state.get("workflow_status") in ("manual_review", "failed") or bool(errors)
    if is_failed_run:
        message = (
            "One or more workflow stages failed before the AI assessment could complete. "
            "An authorised reviewer must inspect the errors below and record a manual decision "
            "with a mandatory rationale explaining the basis for that decision."
        )
        review_type = "failed_run_manual_review"
    else:
        message = "An authorised reviewer must accept/override the recommendation or request re-analysis."
        review_type = "human_review_required"
    recommendation = state.get("ai_recommendation")
    if is_failed_run or not scoring.has_substantive_recommendation(recommendation):
        recommendation = scoring.incomplete_assessment_advisory()

    payload = {
        "type": review_type,
        "is_failed_run": is_failed_run,
        "failure_errors": errors,
        "screening_run_id": state.get("screening_run_id"),
        "candidate_reference": state.get("candidate_reference"),
        "recommendation": recommendation,
        "evidence_coverage": state.get("evidence_coverage"),
        "validation": state.get("validation"),
        "assessments": state.get("assessments"),
        "reanalysis_count": state.get("reanalysis_count", 0),
        "message": message,
    }
    decision = interrupt(payload)
    if not decision or not decision.get("action"):
        return {"workflow_status": "awaiting_review",
                "ai_recommendation": recommendation,
                "timings": _timed(state, "human_review", started)}

    if decision["action"] == "request_reanalysis":
        if state.get("reanalysis_count", 0) >= settings.max_reanalysis:
            return {"workflow_status": "manual_review",
                    "ai_recommendation": scoring.incomplete_assessment_advisory(),
                    "reanalysis_request": {},
                    "errors": _errors(state, "reanalysis_limit",
                                      "Maximum re-analysis attempts reached; manual review required."),
                    "timings": _timed(state, "human_review", started)}
        count = state.get("reanalysis_count", 0) + 1
        _audit(db, state, "screening.reanalysis_requested",
               detail={"attempt": count, "rationale": decision.get("rationale", "")})
        return {
            "reanalysis_count": count,
            "reanalysis_request": decision,
            "human_decision": {},
            "ai_recommendation": {},
            # A successful re-analysis supersedes the earlier failure. If the retry fails again,
            # the new assessment node records the new error.
            "errors": [],
            "workflow_status": "processing",
            "timings": _timed(state, "human_review", started),
        }

    decision = {**decision, "recorded_at": datetime.now(timezone.utc).isoformat()}
    _audit(db, state, "screening.human_decision",
           detail={"action": decision["action"], "final_decision": decision.get("final_decision"),
                   "reviewer_id": decision.get("reviewer_id")})
    return {
        "human_decision": decision,
        "reanalysis_request": {},
        "ai_recommendation": recommendation,
        "workflow_status": "completed",
        "timings": _timed(state, "human_review", started),
    }


def reporting_node(db: Session, state: dict) -> dict:
    started = time.perf_counter()
    decision = state.get("human_decision") or {}
    if not decision.get("final_decision") or not (decision.get("rationale") or "").strip():
        return {
            "workflow_status": "manual_review",
            "errors": _errors(state, "report_without_decision",
                              "A final report requires a human decision and rationale."),
            "timings": _timed(state, "reporting", started),
        }
    run = db.get(ScreeningRun, state["screening_run_id"])
    timeline = []
    if run:
        events = (db.query(AuditEvent)
                  .filter(AuditEvent.correlation_id == run.correlation_id)
                  .order_by(AuditEvent.id).all())
        timeline = [{"action": e.action, "actor_role": e.actor_role, "outcome": e.outcome,
                     "at": e.created_at.isoformat() if e.created_at else None,
                     "detail": e.detail} for e in events]
    # Freeze citation provenance into the report itself so it stays self-contained even after
    # the job criteria or stored chunks change.
    evidence_by_criterion = {
        block["criterion_id"]: block for block in (state.get("retrieved_evidence") or [])
    }
    criteria_by_id = {c["id"]: c for c in (state.get("criteria") or [])}
    report_assessments = []
    for item in state.get("assessments", []):
        block = evidence_by_criterion.get(item.get("criterion_id"), {})
        hits = {hit["chunk_uid"]: hit for hit in block.get("evidence", [])}
        cited = [hits[cid] for cid in (item.get("evidence_chunk_ids") or []) if cid in hits]
        criterion = criteria_by_id.get(item.get("criterion_id"), {})
        report_assessments.append({
            **item,
            "criterion_name": criterion.get("name", ""),
            "criterion_type": criterion.get("type", ""),
            "page_refs": sorted({hit["page"] for hit in cited if hit.get("page") is not None}),
            "section_refs": sorted({hit["section"] for hit in cited if hit.get("section")}),
        })

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_type": "manual_review_of_failed_run" if state.get("errors") else "ai_assessment",
        "job": state.get("job"),
        "criteria": state.get("criteria", []),
        "criteria_version": state.get("criteria_version"),
        "candidate_reference": state.get("candidate_reference"),
        "assessments": report_assessments,
        "retrieved_evidence": state.get("retrieved_evidence", []),
        "validation": state.get("validation"),
        "evidence_coverage": state.get("evidence_coverage"),
        "candidate_summary": (state.get("model_summary") or "").strip(),
        "ai_recommendation": state.get("ai_recommendation"),
        "human_decision": decision,
        "reviewer": {"id": decision.get("reviewer_id"), "name": decision.get("reviewer_name"),
                     "role": decision.get("reviewer_role")},
        "override": decision.get("action") == "override",
        "workflow_errors": state.get("errors", []),
        "configuration": {
            "embedding_model": settings.embedding_model,
            "llm_provider": (state.get("llm_metadata") or {}).get("provider"),
            "llm_model": (state.get("llm_metadata") or {}).get("model"),
            "prompt_version": settings.prompt_version,
            "top_k": settings.top_k,
            "criteria_version": state.get("criteria_version"),
            "fallback_used": bool((state.get("llm_metadata") or {}).get("fallback_used")),
        },
        "llm_metadata": state.get("llm_metadata", {}),
        "privacy": state.get("privacy"),
        "audit_timeline": timeline,
    }
    if run:
        run.report = report
    _audit(db, state, "screening.report_generated")
    return {"report": report, "workflow_status": "completed",
            "timings": _timed(state, "reporting", started)}
