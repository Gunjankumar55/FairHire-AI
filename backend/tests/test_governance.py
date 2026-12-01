"""Four-role permissions, On Hold, authenticated PDF serving and the candidate e-mail flow."""
from tests.helpers import SAMPLE_RESUME, make_pdf
from tests.test_screening_workflow import _approved_job
from app.database.models import ScreeningRun


def _run(client, headers_for, decision=None, action="accept"):
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    if decision:
        response = client.post(
            f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
            json={"action": action, "final_decision": decision, "rationale": "Evidence reviewed."},
        )
        assert response.status_code == 200, response.text
        run = response.json()
    return job, resume, run


def test_only_recruiter_records_decision(client, headers_for):
    job, resume, _ = _run(client, headers_for)
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    for role in ("hiring_manager", "hr_operations", "system_admin"):
        response = client.post(
            f"/screenings/{run['id']}/review", headers=headers_for(role),
            json={"action": "accept", "final_decision": "interview", "rationale": "x"},
        )
        assert response.status_code == 403


def test_on_hold_decision_is_recorded_and_reported(client, headers_for):
    job, _, _ = _run(client, headers_for)
    run = client.get("/screenings").json()[0]
    response = client.post(
        f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
        json={"action": "accept", "final_decision": "hold", "rationale": "Waiting for budget."},
    )
    assert response.status_code == 200, response.text
    assert response.json()["human_decision"]["final_decision"] == "hold"
    pipeline = client.get(f"/jobs/{job['id']}/pipeline").json()
    assert pipeline["candidates"][0]["stage"] == "hold"
    report_response = client.get(f"/screenings/{run['id']}/report")
    assert report_response.status_code == 200
    assert "audit_timeline" not in report_response.json()
    report = client.get(
        f"/screenings/{run['id']}/report", headers=headers_for("system_admin")
    ).json()
    assert report["audit_timeline"]
    assert report["human_decision"]["final_decision"] == "hold"


def test_selected_decision_is_in_governance_and_admin_policy(client, headers_for):
    _run(client, headers_for, decision="selected")

    governance = client.get(
        "/compliance/dashboard", headers=headers_for("hr_operations")
    ).json()
    admin = client.get(
        "/admin/overview", headers=headers_for("system_admin")
    ).json()

    assert governance["decision_mix"]["selected"] == 1
    assert admin["policy"]["decision_options"]["selected"] == "Selected"


def test_email_draft_requires_decision_and_records_prepared_not_sent(client, headers_for):
    _, _, pending = _run(client, headers_for)
    draft = client.post(
        f"/screenings/{pending['id']}/communication/draft",
        json={"recipient": "candidate@example.com", "note": ""},
    )
    assert draft.status_code == 409

    client.post(
        f"/screenings/{pending['id']}/review", headers=headers_for("recruiter"),
        json={"action": "accept", "final_decision": "interview", "rationale": "Good evidence."},
    )
    draft = client.post(
        f"/screenings/{pending['id']}/communication/draft",
        json={"recipient": "candidate@example.com", "note": "Two slots available."},
    )
    assert draft.status_code == 200, draft.text
    body = draft.json()
    assert "interview" in body["subject"].lower() or "Interview" in body["subject"]
    assert body["mailto"].startswith("mailto:candidate@example.com")

    unconfirmed = client.post(
        f"/screenings/{pending['id']}/communication/prepare",
        json={"recipient": "candidate@example.com", "subject": body["subject"],
              "body": body["body"], "prepared_confirmed": False},
    )
    assert unconfirmed.status_code == 422

    prepared = client.post(
        f"/screenings/{pending['id']}/communication/prepare",
        json={"recipient": "candidate@example.com", "subject": body["subject"],
              "body": body["body"], "prepared_confirmed": True},
    )
    assert prepared.status_code == 200, prepared.text
    assert prepared.json()["status"] == "prepared_not_sent"
    assert prepared.json()["sent"] is False
    actions = {
        e["action"] for e in client.get(
            "/audit-logs", headers=headers_for("system_admin")
        ).json()
    }
    assert "screening.communication_prepared" in actions


def test_hr_operations_can_prepare_candidate_communication(client, headers_for):
    _, _, run = _run(client, headers_for, decision="interview")
    hr = headers_for("hr_operations")
    draft = client.post(
        f"/screenings/{run['id']}/communication/draft",
        headers=hr,
        json={"recipient": "candidate@example.com", "note": "HR follow-up."},
    )
    assert draft.status_code == 200, draft.text
    body = draft.json()

    prepared = client.post(
        f"/screenings/{run['id']}/communication/prepare",
        headers=hr,
        json={"recipient": "candidate@example.com", "subject": body["subject"],
              "body": body["body"], "prepared_confirmed": True},
    )
    assert prepared.status_code == 200, prepared.text
    assert prepared.json()["status"] == "prepared_not_sent"
    assert prepared.json()["sent"] is False


def test_pdf_is_served_only_with_auth(anon_client, client, headers_for):
    _, resume, _ = _run(client, headers_for)
    response = client.get(f"/resumes/{resume['id']}/file")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert anon_client.get(f"/resumes/{resume['id']}/file").status_code == 401


def test_recruiter_links_are_optional_and_validated(client, headers_for):
    _, resume, _ = _run(client, headers_for)
    bad = client.put(f"/resumes/{resume['id']}/links",
                     json={"links": [{"type": "github", "url": "javascript:alert(1)"}]})
    assert bad.status_code == 422
    good = client.put(
        f"/resumes/{resume['id']}/links",
        json={"links": [{"type": "linkedin", "url": "https://linkedin.com/in/synthetic-demo"}]},
    )
    assert good.status_code == 200, good.text
    urls = [link["url"] for link in good.json()["links"]]
    assert "https://linkedin.com/in/synthetic-demo" in urls


def test_governance_dashboard_is_available_to_hr_and_admin_only(client, headers_for):
    assert client.get("/admin/overview").status_code == 403
    assert client.get("/compliance/dashboard").status_code == 403
    assert client.get("/compliance/dashboard", headers=headers_for("hr_operations")).status_code == 200
    assert client.get("/compliance/governance", headers=headers_for("hr_operations")).status_code == 200
    assert client.get("/compliance/dashboard", headers=headers_for("hiring_manager")).status_code == 403
    assert client.get("/audit-logs/export", headers=headers_for("hr_operations")).status_code == 200
    assert client.get("/admin/overview", headers=headers_for("system_admin")).status_code == 200
    overview = client.get("/admin/overview", headers=headers_for("system_admin")).json()
    assert len(overview["users"]) == 4
    assert len(overview["permission_actions"]) == 3
    assert overview["model_configuration"]["embedding_model"]


def test_compliance_attention_messages_hide_validation_internals(client, headers_for, db_session_factory):
    _, _, result = _run(client, headers_for)
    db = db_session_factory()
    try:
        run = db.get(ScreeningRun, result["id"])
        run.validation = {
            "flags": [{
                "type": "invalid_evidence_id",
                "severity": "error",
                "message": "Chunk internal-123 was not retrieved for this criterion.",
            }]
        }
        db.commit()
    finally:
        db.close()

    incidents = client.get(
        "/compliance/dashboard", headers=headers_for("hr_operations")
    ).json()["incidents"]
    incident = next(row for row in incidents if row["screening_id"] == result["id"])
    reason = incident["validation_flags"][0]["message"]
    assert "resume-source reference could not be verified" in reason
    assert "internal-123" not in reason


def test_recall_is_not_returned_by_user_facing_metrics(client, headers_for):
    evaluation = client.get("/evaluation").json()
    if evaluation["status"] == "available":
        assert "recall_at_3" not in evaluation.get("metrics", {})
        assert "recall" not in evaluation.get("method", "").lower()

    dashboard = client.get(
        "/compliance/dashboard", headers=headers_for("hr_operations")
    ).json()
    assert "recall_at_3" not in dashboard["evaluation"]


def test_audit_delete_is_admin_only_and_logs_the_clear(client, headers_for):
    client.post("/jobs", json={
        "title": "Audit test role",
        "criteria": [
            {"name": "Python", "type": "mandatory"},
            {"name": "SQL", "type": "mandatory"},
            {"name": "REST API", "type": "preferred"},
        ],
    })
    initial_count = len(client.get(
        "/audit-logs", headers=headers_for("system_admin")
    ).json())

    denied = client.delete("/audit-logs", headers=headers_for("recruiter"))
    assert denied.status_code == 403

    cleared = client.delete("/audit-logs", headers=headers_for("system_admin"))
    assert cleared.status_code == 200
    assert cleared.json()["deleted_count"] == initial_count
    remaining = client.get("/audit-logs", headers=headers_for("system_admin")).json()
    assert [event["action"] for event in remaining] == ["audit.logs_cleared"]
