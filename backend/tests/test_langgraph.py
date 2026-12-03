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


def test_assessment_receives_only_final_selected_evidence(client, headers_for, monkeypatch):
    from app.graph import nodes
    from app.services.assessment import FakeLLMClient

    captured = []

    class CaptureClient:
        provider = "fake"
        model = "capture-test"

        def assess(self, job, criteria, evidence_bundle, repair_note=None):
            captured.extend(evidence_bundle)
            return FakeLLMClient().assess(job, criteria, evidence_bundle, repair_note)

    monkeypatch.setattr(nodes.assessment_engine, "get_llm_client", lambda: CaptureClient())
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()

    assert run["status"] == "awaiting_review"
    assert all(len(block["evidence"]) <= 3 for block in captured)
    assert all("candidate_evidence" not in block for block in captured)
    rest = next(block for block in run["retrieved_evidence"]
                if block["criterion"] == "REST API development")
    assert len(rest["candidate_evidence"]) >= len(rest["evidence"])


class _AlwaysFailingClient:
    provider = "fake"
    model = "deliberately-failing-client"

    def assess(self, job, criteria, evidence_bundle, repair_note=None):
        raise RuntimeError("Simulated model outage for the failure-path test.")


class _UnavailableProviderClient:
    provider = "google"
    model = "gemini-3.5-flash-lite"

    def assess(self, job, criteria, evidence_bundle, repair_note=None):
        raise RuntimeError("503 service unavailable")


class _FailingDeterministicClient:
    def assess(self, job, criteria, evidence_bundle, repair_note=None):
        raise RuntimeError("deterministic fallback failed")


def test_provider_outage_uses_labeled_deterministic_fallback(
    client, headers_for, monkeypatch
):
    from app.core.config import settings
    from app.graph import nodes

    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()
    monkeypatch.setattr(settings, "llm_fallback_on_error", True)
    monkeypatch.setattr(
        nodes.assessment_engine, "get_llm_client", lambda: _UnavailableProviderClient()
    )

    response = client.post(
        "/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}
    )

    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] == "awaiting_review"
    assert run["assessments"]
    assert run["configuration"]["fallback_used"] is True
    assert run["llm_metadata"]["provider"] == "google-fallback-fake"


def test_fallback_failure_is_recorded_and_routes_to_manual_review(
    client, headers_for, monkeypatch
):
    from app.graph import nodes

    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()
    monkeypatch.setattr(settings, "llm_fallback_on_error", True)
    monkeypatch.setattr(
        nodes.assessment_engine, "get_llm_client", lambda: _UnavailableProviderClient()
    )
    monkeypatch.setattr(
        nodes.assessment_engine, "FakeLLMClient", lambda: _FailingDeterministicClient()
    )

    response = client.post(
        "/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}
    )

    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] == "manual_review"
    assert "deterministic fallback failed" in run["errors"][-1]["message"]
    assert run["llm_metadata"]["fallback_used"] is False
    assert run["llm_metadata"]["fallback_error"] == "deterministic fallback failed"
    assert run["ai_recommendation"]["stance"] == "caution"
    assert "assessment could not be completed" in run["ai_recommendation"]["text"]


def test_failed_run_still_reaches_human_review_and_can_be_decided(
    client, headers_for, monkeypatch
):
    """A broken assessment must not dead-end: the run pauses for a real human decision
    and the report is explicitly marked as a manual review of a failed run."""
    from app.graph import nodes

    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()

    monkeypatch.setattr(
        nodes.assessment_engine, "get_llm_client", lambda: _AlwaysFailingClient()
    )
    r = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]})
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "manual_review"
    assert run["errors"], "the assessment failure must be recorded"
    assert run["assessments"] == []
    assert run["ai_recommendation"]["stance"] == "caution"
    assert run["ai_recommendation"]["is_hiring_decision"] is False

    # No report may exist before the human decision, even for a failed run.
    assert client.get(f"/screenings/{run['id']}/report").status_code == 409

    r = client.post(
        f"/screenings/{run['id']}/review",
        headers=headers_for("recruiter"),
        json={"action": "accept", "final_decision": "reject",
              "rationale": "Model unavailable; reviewed the resume manually and rejected."},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"
    assert r.json()["human_decision"]["original_recommendation"] == "assessment_incomplete"

    report = client.get(f"/screenings/{run['id']}/report")
    assert report.status_code == 200
    body = report.json()
    assert body["run_type"] == "manual_review_of_failed_run"
    assert body["ai_recommendation"]["stance"] == "caution"
    assert body["human_decision"]["original_recommendation"] == "assessment_incomplete"
    assert body["workflow_errors"]
    assert body["human_decision"]["final_decision"] == "reject"


def test_reanalysis_loop_and_retry_cap(client, headers_for):
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()

    for attempt in (1, 2):
        r = client.post(f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
                        json={"action": "request_reanalysis",
                              "rationale": f"Please re-check evidence (attempt {attempt})."})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "awaiting_review"
        assert body["reanalysis_count"] == attempt

    # Third request exceeds the cap of two retries.
    r = client.post(f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
                    json={"action": "request_reanalysis", "rationale": "Try again."})
    assert r.status_code == 200
    assert r.json()["status"] == "manual_review"
    # No report can exist without a final human decision.
    assert client.get(f"/screenings/{run['id']}/report").status_code == 409
