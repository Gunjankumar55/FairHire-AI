"""Conditional routing for the screening graph.

Failure paths never reach reporting. Only a recorded human decision may continue to reporting.
"""
from langgraph.graph import END

COMPLETE = "completed"
FAILED = "failed"
MANUAL = "manual_review"


def after_resume_processing(state: dict) -> str:
    return "retrieval" if state.get("workflow_status") == "processing" else END


def after_retrieval(state: dict) -> str:
    return "assessment" if state.get("workflow_status") == "processing" else END


def after_assessment(state: dict) -> str:
    return "responsible_ai_validation" if state.get("workflow_status") == "processing" else END


def after_validation(state: dict) -> str:
    # Even a fatal validation result is shown to a human; nothing is auto-finalised.
    return "human_review" if state.get("workflow_status") == "processing" else END


def after_human_review(state: dict) -> str:
    decision = state.get("human_decision") or {}
    if state.get("reanalysis_request"):
        return "retrieval"
    if decision.get("final_decision"):
        return "reporting"
    return END


def after_reporting(state: dict) -> str:
    return END
