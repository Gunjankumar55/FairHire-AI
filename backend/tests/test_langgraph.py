"""LangGraph structure, real interrupt, SQLite checkpoint persistence and re-analysis loop."""
from app.core.config import settings
from app.graph.workflow import build_workflow
from tests.helpers import SAMPLE_RESUME, make_pdf
from tests.test_screening_workflow import JOB, _approved_job


def test_all_six_mandatory_nodes_exist(db_session_factory):
    db = db_session_factory()
    graph = build_workflow(db)
    names = set(graph.get_graph().nodes)
    db.close()
    assert {"resume_processing", "retrieval", "assessment", "responsible_ai_validation",
            "human_review", "reporting"}.issubset(names)


def test_interrupt_is_persisted_in_sqlite_checkpoint(client, headers_for, db_session_factory):
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    assert run["status"] == "awaiting_review"
    assert settings.checkpoint_db.exists()

    # New session + new compiled graph = simulates a backend restart.
    db = db_session_factory()
    from app.database.models import ScreeningRun

    row = db.get(ScreeningRun, run["id"])
    graph = build_workflow(db)
    snapshot = graph.get_state({"configurable": {"thread_id": row.graph_thread_id}})
    db.close()
    assert snapshot.values["screening_run_id"] == run["id"]
    assert "human_review" in (snapshot.next or ())
    assert snapshot.values["assessments"]


def test_reanalysis_loop_and_retry_cap(client, headers_for):
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()

    for attempt in (1, 2):
        r = client.post(f"/screenings/{run['id']}/review", headers=headers_for("reviewer"),
                        json={"action": "request_reanalysis",
                              "rationale": f"Please re-check evidence (attempt {attempt})."})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "awaiting_review"
        assert body["reanalysis_count"] == attempt

    # Third request exceeds the cap of two retries.
    r = client.post(f"/screenings/{run['id']}/review", headers=headers_for("reviewer"),
                    json={"action": "request_reanalysis", "rationale": "Try again."})
    assert r.status_code == 200
    assert r.json()["status"] == "manual_review"
    # No report can exist without a final human decision.
    assert client.get(f"/screenings/{run['id']}/report").status_code == 409
