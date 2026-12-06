"""Rubric library, action cards, Kanban moves and the simulated outbox."""
from app.services import mail_delivery
from tests.helpers import SAMPLE_RESUME, make_pdf
from tests.test_screening_workflow import _approved_job


def _run(client, headers_for, decision=None):
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME + "\nEmail: aarav@example.com"]),
                        "application/pdf")},
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    if decision:
        response = client.post(
            f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
            json={"action": "accept", "final_decision": decision, "rationale": "Evidence reviewed."},
        )
        assert response.status_code == 200, response.text
        run = response.json()
    return job, resume, run


def test_approved_criteria_can_be_saved_as_versioned_template(client, headers_for):
    job, _, _ = _run(client, headers_for)
    recruiter = headers_for("recruiter")
    first = client.post(
        f"/criteria-templates/from-job/{job['id']}", headers=recruiter,
        json={"name": "Java Backend Fresher", "description": "Reusable rubric."},
    )
    assert first.status_code == 201, first.text
    assert first.json()["version"] == 1
    assert len(first.json()["criteria"]) >= 3

    second = client.post(
        f"/criteria-templates/from-job/{job['id']}", headers=recruiter,
        json={"name": "Java Backend Fresher", "description": "Refreshed rubric."},
    )
    assert second.status_code == 201, second.text
    assert second.json()["version"] == 2

    listed = client.get("/criteria-templates").json()
    assert sorted(row["version"] for row in listed) == [1, 2]


def test_deleting_a_rubric_removes_all_saved_versions(client, headers_for):
    job, _, _ = _run(client, headers_for)
    recruiter = headers_for("recruiter")
    first = client.post(
        f"/criteria-templates/from-job/{job['id']}", headers=recruiter,
        json={"name": "Remove all rubric versions"},
    ).json()
    latest = client.post(
        f"/criteria-templates/from-job/{job['id']}", headers=recruiter,
        json={"name": "Remove all rubric versions"},
    ).json()
    survivor = client.post(
        f"/criteria-templates/from-job/{job['id']}", headers=recruiter,
        json={"name": "Keep this rubric"},
    ).json()

    deleted = client.delete(f"/criteria-templates/{latest['id']}", headers=recruiter)

    assert deleted.status_code == 204
    remaining = client.get("/criteria-templates", headers=recruiter).json()
    assert not any(
        row["id"] in {first["id"], latest["id"]}
        for row in remaining
    )
    assert any(row["id"] == survivor["id"] for row in remaining)
    assert client.get(f"/jobs/{job['id']}").status_code == 200


def test_deleting_a_job_keeps_the_rubric_library(client, headers_for):
    job, _, _ = _run(client, headers_for)
    recruiter = headers_for("recruiter")
    saved = client.post(
        f"/criteria-templates/from-job/{job['id']}", headers=recruiter,
        json={"name": "Survives deletion"},
    ).json()
    deleted = client.delete(f"/jobs/{job['id']}", headers=recruiter)
    assert deleted.status_code == 204, deleted.text
    templates = client.get("/criteria-templates").json()
    kept = next(row for row in templates if row["id"] == saved["id"])
    assert kept["job_id"] is None


def test_unapproved_job_criteria_cannot_become_a_template(client, headers_for):
    job = client.post("/jobs", json={
        "title": "Draft Role",
        "criteria": [
            {"name": "Python", "type": "mandatory"},
            {"name": "SQL", "type": "mandatory"},
            {"name": "REST", "type": "preferred"},
        ],
    }).json()
    response = client.post(
        f"/criteria-templates/from-job/{job['id']}", headers=headers_for("recruiter"),
        json={"name": "Should not save"},
    )
    assert response.status_code == 409


def test_candidate_email_send_is_confirmed_and_stored_as_simulated_without_smtp(client, headers_for):
    _, _, run = _run(client, headers_for, decision="shortlist")
    url = f"/screenings/{run['id']}/communication/send"
    payload = {
        "recipient": "candidate@example.com", "subject": "Next step",
        "body": "Thank you for applying.",
    }
    unconfirmed = client.post(url, headers=headers_for("recruiter"), json={**payload, "confirmed": False})
    assert unconfirmed.status_code == 422

    sent = client.post(url, headers=headers_for("recruiter"), json={**payload, "confirmed": True})
    assert sent.status_code == 200, sent.text
    assert sent.json()["delivery_mode"] == "simulated"
    assert sent.json()["sent"] is False
    assert sent.json()["message"]["status"] == "SIMULATED"

    outbox = client.get(f"/screenings/{run['id']}/outbox", headers=headers_for("recruiter")).json()
    assert outbox[0]["subject"] == "Next step"


def test_candidate_email_uses_smtp_and_records_sent_outbox(client, headers_for, monkeypatch):
    _, _, run = _run(client, headers_for, decision="shortlist")
    delivered = {}

    def fake_deliver_email(recipient, subject, body):
        delivered.update(recipient=recipient, subject=subject, body=body)
        return {"delivery_mode": "smtp"}

    monkeypatch.setattr(mail_delivery, "deliver_email", fake_deliver_email)
    response = client.post(
        f"/screenings/{run['id']}/communication/send",
        headers=headers_for("recruiter"),
        json={
            "recipient": "candidate@example.com",
            "subject": "Next step",
            "body": "Thank you for applying.",
            "confirmed": True,
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["sent"] is True
    assert response.json()["delivery_mode"] == "smtp"
    assert response.json()["message"]["status"] == "SENT_TO_CANDIDATE"
    assert delivered["recipient"] == "candidate@example.com"


def test_recruiter_sees_plain_language_progress_and_pause_point(client, headers_for):
    _, _, run = _run(client, headers_for)
    response = client.get(
        f"/screenings/{run['id']}/progress", headers=headers_for("recruiter")
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["paused"] is True
    assert body["current_step"] == "human_review"
    assert body["completed_steps"] == 4
    assert body["steps"][4]["status"] == "paused"
    assert body["steps"][4]["label"] == "Waiting for your decision"
    assert "resume_processing" not in " ".join(step["label"] for step in body["steps"])
    assert "pause" in body["message"].lower()


def test_admin_can_inspect_live_workflow_nodes_and_rag_flow(client, headers_for):
    _, _, run = _run(client, headers_for)
    admin = headers_for("system_admin")

    denied = client.get("/admin/workflow/activity", headers=headers_for("recruiter"))
    assert denied.status_code == 403

    activity = client.get("/admin/workflow/activity", headers=admin)
    assert activity.status_code == 200, activity.text
    row = next(item for item in activity.json()["runs"] if item["id"] == run["id"])
    assert row["paused"] is True
    assert row["current_node"] == "human_review"

    detail = client.get(f"/admin/workflow/runs/{run['id']}", headers=admin)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["paused"] is True
    assert body["rag"]["criteria_count"] >= 3
    assert body["rag"]["passages_selected"] > 0
    assert body["database"]["resume_chunks_stored"] > 0
    states = {node["name"]: node["status"] for node in body["nodes"]}
    assert states["human_review"] == "paused"
    assert states["resume_processing"] == "completed"
    assert states["reporting"] == "pending"


def test_recruiter_can_hand_a_task_to_hr_and_hr_resolves_it(client, headers_for):
    _, _, run = _run(client, headers_for, decision="interview")
    delegated = client.post(
        f"/screenings/{run['id']}/delegate-to-hr", headers=headers_for("recruiter"),
        json={"kind": "schedule_interview", "message": "Please agree a slot.", "priority": "high"},
    )
    assert delegated.status_code == 200, delegated.text

    notifications = client.get("/hr/notifications", headers=headers_for("hr_operations")).json()
    assert notifications[0]["priority"] == "high"
    assert notifications[0]["message"] == "Please agree a slot."

    resolved = client.post(
        f"/hr/notifications/{notifications[0]['id']}/resolve",
        headers=headers_for("hr_operations"), json={"note": "Slot sent."},
    )
    assert resolved.status_code == 200, resolved.text
    assert client.get("/hr/notifications", headers=headers_for("hr_operations")).json() == []


def test_board_move_updates_state_and_creates_hr_task_for_interview(client, headers_for):
    job, _, run = _run(client, headers_for)
    recruiter = headers_for("recruiter")
    denied = client.post(
        f"/screenings/{run['id']}/board-move", headers=headers_for("system_admin"),
        json={"column": "human_approved", "rationale": "Admin cannot make hiring decisions."},
    )
    assert denied.status_code == 403

    moved = client.post(
        f"/screenings/{run['id']}/board-move", headers=recruiter,
        json={"column": "human_approved", "rationale": "Strong evidence."},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["screening"]["human_decision"]["final_decision"] == "shortlist"
    expected_action = (
        "accept" if run["ai_recommendation"]["code"] == "supports_progress" else "override"
    )
    assert moved.json()["screening"]["human_decision"]["action"] == expected_action
    assert "draft" not in moved.json()

    interview = client.post(
        f"/screenings/{run['id']}/board-move", headers=recruiter,
        json={"column": "interview_scheduled", "rationale": "Invite for interview."},
    )
    assert interview.status_code == 200, interview.text
    assert interview.json()["hr_task"]["kind"] == "schedule_interview"
    assert interview.json()["screening"]["human_decision"]["final_decision"] == "interview"
    assert interview.json()["screening"]["human_decision"]["action"] == expected_action

    duplicate = client.post(
        f"/screenings/{run['id']}/board-move", headers=recruiter,
        json={"column": "interview_scheduled", "rationale": "Duplicate move."},
    )
    assert duplicate.status_code == 409

    rejected = client.post(
        f"/screenings/{run['id']}/board-move", headers=recruiter,
        json={"column": "rejected", "rationale": "Decision corrected after review."},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["screening"]["human_decision"]["final_decision"] == "reject"
    assert rejected.json()["screening"]["human_decision"]["action"] == "override"

    rescheduled = client.post(
        f"/screenings/{run['id']}/board-move", headers=recruiter,
        json={"column": "interview_scheduled", "rationale": "Interview reconsidered."},
    )
    assert rescheduled.status_code == 200, rescheduled.text
    assert rescheduled.json()["hr_task"]["id"] == interview.json()["hr_task"]["id"]
    selected = client.post(
        f"/screenings/{run['id']}/board-move", headers=recruiter,
        json={"column": "offer", "rationale": "Interview completed; select for the role."},
    )
    assert selected.status_code == 200, selected.text
    assert selected.json()["screening"]["human_decision"]["final_decision"] == "selected"
    assert selected.json()["screening"]["application_status"] == "selected"
    assert selected.json()["screening"]["human_decision"]["rationale"] == (
        "Interview completed; select for the role."
    )
    tasks = client.get("/hr/notifications", headers=headers_for("hr_operations")).json()
    assert len(tasks) == 1
    assert tasks[0]["kind"] == "schedule_interview"
    assert client.get(f"/jobs/{job['id']}/pipeline").json()["candidates"][0]["candidate_email"]


def test_board_move_reports_checkpoint_failure_without_saving_move(
    client, headers_for, monkeypatch
):
    job, _, run = _run(client, headers_for)

    class FailedWorkflow:
        def update_state(self, *args, **kwargs):
            raise RuntimeError("checkpoint unavailable")

    monkeypatch.setattr("app.api.screenings.build_workflow", lambda db: FailedWorkflow())
    response = client.post(
        f"/screenings/{run['id']}/board-move", headers=headers_for("recruiter"),
        json={"column": "human_approved", "rationale": "Move should roll back."},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "workflow_state_update_failed"
    candidate = next(
        row for row in client.get(f"/jobs/{job['id']}/pipeline").json()["candidates"]
        if row["screening_id"] == run["id"]
    )
    assert candidate["decision"] is None
    assert candidate["application_status"] == "screening"


def test_offer_uses_offer_letter_and_outbox_tables(client, headers_for):
    _, _, run = _run(client, headers_for, decision="selected")
    hr = headers_for("hr_operations")
    manager = headers_for("hiring_manager")
    cases = client.get("/hr/dashboard", headers=hr).json()["cases"]
    case_id = next(row["id"] for row in cases if row["screening_id"] == run["id"])
    draft = client.put(
        f"/hr/cases/{case_id}/offer/draft", headers=hr,
        json={
            "subject": "Offer - Backend Developer",
            "body": "We are pleased to offer you the role.",
            "start_date": "2027-01-04",
            "employment_type": "Full-time",
            "location": "Bengaluru",
            "compensation": "INR 12,00,000",
        },
    )
    assert draft.status_code == 200, draft.text
    case = draft.json()
    assert case["offer"]["status"] == "pending_approval"
    assert case["offer"]["letter_version"] == 1

    approved = client.post(
        f"/hr/cases/{case_id}/offer/approve", headers=manager,
        json={"decision": "approve", "note": "Approved."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["offer"]["status"] == "approved"

    sent = client.post(
        f"/hr/cases/{case_id}/offer/send", headers=hr,
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["outbox_message"]["status"] == "SENT_TO_CANDIDATE"
    assert sent.json()["outbox_message"]["delivery_mode"] == "simulated"

    outbox = client.get("/hr/outbox", headers=hr).json()
    assert outbox[0]["subject"] == "Offer - Backend Developer"
    admin_outbox = client.get("/hr/outbox", headers=headers_for("system_admin"))
    assert admin_outbox.status_code == 200
    assert admin_outbox.json()[0]["body"] == "We are pleased to offer you the role."
    assert client.get("/hr/outbox", headers=headers_for("recruiter")).status_code == 403
