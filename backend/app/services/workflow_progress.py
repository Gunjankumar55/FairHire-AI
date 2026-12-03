"""Read-only helpers for showing persisted LangGraph progress.

The same checkpoint snapshot powers two views:
- the administrator's technical monitor, which shows node names and RAG/DB details;
- the recruiter's plain-language step tracker, which uses only friendly labels.
"""
from datetime import datetime

WORKFLOW_NODES = [
    {
        "name": "resume_processing",
        "label": "Resume processing",
        "plain": "Extract the resume, remove protected details, split it into passages, and store embeddings.",
    },
    {
        "name": "retrieval",
        "label": "Evidence retrieval (RAG)",
        "plain": "Search the stored passages for the strongest evidence for each approved criterion.",
    },
    {
        "name": "assessment",
        "label": "Evidence assessment",
        "plain": "Ask the AI model to quote and classify the retrieved evidence for every criterion.",
    },
    {
        "name": "responsible_ai_validation",
        "label": "Responsible-AI validation",
        "plain": "Check that quotes exist, calculate coverage, and apply fairness and safety warnings.",
    },
    {
        "name": "human_review",
        "label": "Human review pause",
        "plain": "The workflow stops here until an authorised recruiter records a decision and rationale.",
    },
    {
        "name": "reporting",
        "label": "Report and audit",
        "plain": "Freeze the evidence, decision, and audit trail into the final report.",
    },
]

RECRUITER_STEPS = {
    "resume_processing": {
        "label": "Reading the resume",
        "description": "Personal details are hidden and the resume is prepared for evidence search.",
    },
    "retrieval": {
        "label": "Finding evidence",
        "description": "The strongest resume passages are matched to each approved requirement.",
    },
    "assessment": {
        "label": "Assessing the evidence",
        "description": "Each requirement gets a quoted source or a clear “no evidence found” note.",
    },
    "responsible_ai_validation": {
        "label": "Running responsible-AI checks",
        "description": "Quotes, coverage, and safety warnings are checked before review.",
    },
    "human_review": {
        "label": "Waiting for your decision",
        "description": "The screening pauses here until a recruiter reviews the evidence and decides.",
    },
    "reporting": {
        "label": "Preparing the report",
        "description": "The evidence, decision, and reason are frozen into the final report.",
    },
}


def _iso(value) -> str | None:
    if not value:
        return None
    return value if isinstance(value, str) else value.isoformat()


def _as_datetime(value):
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def workflow_snapshot(run, graph) -> dict:
    """Read the persisted checkpoint for one run without changing it."""
    config = {"configurable": {"thread_id": run.graph_thread_id}}
    history = list(graph.get_state_history(config))
    ordered = sorted(history, key=lambda snap: (snap.metadata or {}).get("step", -1))
    current = ordered[-1] if ordered else None

    sequence = []
    interrupt_info = None
    for index, snapshot in enumerate(ordered):
        next_nodes = list(snapshot.next or ())
        if not next_nodes or next_nodes[0] == "__start__":
            continue
        node = next_nodes[0]
        latest = index == len(ordered) - 1
        interrupts = []
        for task in (snapshot.tasks or []):
            interrupts.extend(getattr(task, "interrupts", None) or [])
        for item in interrupts:
            value = getattr(item, "value", None)
            if isinstance(value, dict) and interrupt_info is None:
                interrupt_info = {
                    "type": value.get("type"),
                    "message": value.get("message"),
                    "is_failed_run": bool(value.get("is_failed_run")),
                }
        if latest and interrupts:
            status = "paused"
        elif latest:
            status = "running"
        else:
            status = "completed"
        started_at = snapshot.created_at
        finished_at = ordered[index + 1].created_at if index + 1 < len(ordered) else None
        duration = None
        start_dt, finish_dt = _as_datetime(started_at), _as_datetime(finished_at)
        if start_dt and finish_dt:
            duration = round((finish_dt - start_dt).total_seconds(), 3)
        sequence.append({
            "node": node,
            "label": next((n["label"] for n in WORKFLOW_NODES if n["name"] == node), node),
            "status": status,
            "started_at": _iso(started_at),
            "finished_at": _iso(finished_at),
            "duration_seconds": duration,
        })

    executed = {item["node"]: item for item in sequence}
    active = next((item for item in sequence if item["status"] in ("paused", "running")), None)
    state = dict(current.values) if current and current.values else {}
    has_failure = bool(state.get("errors")) or run.status in ("manual_review", "failed")

    nodes = []
    for meta in WORKFLOW_NODES:
        item = executed.get(meta["name"])
        if item:
            status = item["status"]
        elif has_failure:
            status = "skipped"
        else:
            status = "pending"
        nodes.append({
            **meta,
            "status": status,
            "started_at": item["started_at"] if item else None,
            "finished_at": item["finished_at"] if item else None,
            "duration_seconds": item["duration_seconds"] if item else None,
        })

    return {
        "state": state,
        "nodes": nodes,
        "sequence": sequence,
        "current_node": active["node"] if active else None,
        "paused": bool(active and active["status"] == "paused"),
        "interrupt": interrupt_info,
        "checkpoint_steps": len(history),
        "last_checkpoint_at": _iso(current.created_at) if current else None,
    }
