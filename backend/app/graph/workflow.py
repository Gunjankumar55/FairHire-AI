"""Graph assembly with a SQLite checkpointer so the interrupt survives a backend restart.

All six mandatory BRD nodes are wired. Failure paths (manual_review, failed) now route to
human_review so every run — including failed ones — can receive an authorised human decision.
"""
import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from app.core.config import settings
from app.graph import nodes, routing
from app.graph.state import ScreeningState


def build_workflow(db):
    settings.checkpoint_db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(settings.checkpoint_db), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()

    graph = StateGraph(ScreeningState)
    graph.add_node("resume_processing", lambda state: nodes.resume_processing(db, state))
    graph.add_node("retrieval", lambda state: nodes.retrieval_node(db, state))
    graph.add_node("assessment", lambda state: nodes.assessment_node(db, state))
    graph.add_node("responsible_ai_validation", lambda state: nodes.responsible_ai_validation_node(db, state))
    graph.add_node("human_review", lambda state: nodes.human_review_node(db, state))
    graph.add_node("reporting", lambda state: nodes.reporting_node(db, state))

    graph.add_edge(START, "resume_processing")

    # Failure paths now include "human_review" so failed runs reach an authorised reviewer.
    graph.add_conditional_edges(
        "resume_processing", routing.after_resume_processing,
        {"retrieval": "retrieval", "human_review": "human_review", END: END},
    )
    graph.add_conditional_edges(
        "retrieval", routing.after_retrieval,
        {"assessment": "assessment", "human_review": "human_review", END: END},
    )
    graph.add_conditional_edges(
        "assessment", routing.after_assessment,
        {"responsible_ai_validation": "responsible_ai_validation",
         "human_review": "human_review", END: END},
    )
    graph.add_conditional_edges(
        "responsible_ai_validation", routing.after_validation,
        {"human_review": "human_review", END: END},
    )
    graph.add_conditional_edges(
        "human_review", routing.after_human_review,
        {"retrieval": "retrieval", "reporting": "reporting", END: END},
    )
    graph.add_conditional_edges("reporting", routing.after_reporting, {END: END})
    return graph.compile(checkpointer=saver)
