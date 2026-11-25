"""Conditional routing for the screening graph.

Failure policy (BRD requirement):
  - retrieval / assessment / validation failures set workflow_status = "manual_review"
  - resume_processing hard failures set workflow_status = "failed"
  - BOTH must route to human_review so an authorised reviewer can record a decision
  - Only a completed and decided run may reach reporting
  - Reporting is never reached without a human decision and rationale
"""
from langgraph.graph import END

COMPLETE = "completed"
FAILED = "failed"
MANUAL = "manual_review"
_NEEDS_HUMAN = {MANUAL, FAILED}


def after_resume_processing(state: dict) -> str:
    status = state.get("workflow_status")
    if status == "processing":
        return "retrieval"
    # Even a hard resume-processing failure must reach a reviewer so a decision can be recorded.
    if status in _NEEDS_HUMAN:
        return "human_review"
    return END


def after_retrieval(state: dict) -> str:
    status = state.get("workflow_status")
    if status == "processing":
        return "assessment"
    # Retrieval failures route to human_review — reviewer sees errors, records manual decision.
    if status in _NEEDS_HUMAN:
        return "human_review"
    return END


def after_assessment(state: dict) -> str:
    status = state.get("workflow_status")
    if status == "processing":
        return "responsible_ai_validation"
    # Gemini / assessment failures: reviewer must still decide.
    if status in _NEEDS_HUMAN:
        return "human_review"
    return END


def after_validation(state: dict) -> str:
    # Even fatal validation results go to human_review — nothing is auto-finalised.
    # manual_review (validation failure) and processing (normal path) both reach the reviewer.
    if state.get("workflow_status") in ("processing", MANUAL):
        return "human_review"
    return END


def after_human_review(state: dict) -> str:
    decision = state.get("human_decision") or {}
    if state.get("reanalysis_request"):
        return "retrieval"
    if decision.get("final_decision"):
        return "reporting"
    return END


def after_reporting(state: dict) -> str:
    return END
