"""Shared LangGraph state for one screening run.

Everything the report needs travels in this dict: job/criteria snapshot, processed resume,
retrieval evidence, assessments, Responsible-AI validation, recommendation, human decision,
errors, timings and metadata. Values are plain JSON-serialisable types so the SQLite checkpointer
can persist and restore the workflow across a backend restart.
"""
from typing import TypedDict


class ScreeningState(TypedDict, total=False):
    screening_run_id: int
    correlation_id: str
    job: dict
    criteria: list[dict]
    criteria_version: int
    resume_id: int
    candidate_reference: str
    resume_pages: list[dict]
    resume_text: str
    chunks: list[dict]
    embedding_metadata: dict
    privacy: dict
    retrieved_evidence: list[dict]
    assessments: list[dict]
    assessment_history: list[dict]
    model_summary: str
    validation: dict
    evidence_coverage: dict
    ai_recommendation: dict
    human_decision: dict
    workflow_status: str          # processing | awaiting_review | completed | manual_review | failed
    errors: list[dict]
    timings: dict
    reanalysis_count: int
    reanalysis_request: dict
    report: dict
    llm_metadata: dict
