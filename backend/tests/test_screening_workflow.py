"""End-to-end vertical slice: job -> approval -> upload -> screening -> human review -> report."""
from tests.helpers import SAMPLE_RESUME, make_pdf

JOB = {
    "title": "Junior Python Backend Developer",
    "description": "Build and maintain backend services.",
    "criteria": [
        {"name": "Python programming", "type": "mandatory", "weight": 1.0},
        {"name": "REST API development", "type": "mandatory", "weight": 1.0},
        {"name": "SQL", "type": "mandatory", "weight": 1.0},
        {"name": "FastAPI", "type": "preferred", "weight": 0.5},
        {"name": "Cloud deployment", "type": "preferred", "weight": 0.5},
    ],
}


def _approved_job(client, headers_for):
    r = client.post("/jobs", json=JOB)
    assert r.status_code == 201, r.text
    job = r.json()
    r = client.post(f"/jobs/{job['id']}/approve", headers=headers_for("hiring_manager"))
    assert r.status_code == 200, r.text
    return job


def test_full_screening_workflow(client, headers_for):
    job = _approved_job(client, headers_for)

    r = client.post(
        "/resumes/upload",
        files={"file": ("candidate_a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
        data={"candidate_label": "Aarav Test"},
    )
    assert r.status_code == 201, r.text
    resume = r.json()

    r = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]})
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "awaiting_review"
    assert len(run["assessments"]) == 5
    assert run["ai_recommendation"]["is_hiring_decision"] is False
    statuses = {a["criterion_name"]: a["status"] for a in run["assessments"]}
    assert statuses["Python programming"] == "Evidenced"
    assert statuses["REST API development"] == "Evidenced"
    assert statuses["SQL"] == "Evidenced"

    # Evidence provenance is preserved.
    strong = next(a for a in run["assessments"] if a["criterion_name"] == "REST API development")
    assert strong["evidence_chunk_ids"]
    assert strong["evidence"][0]["page"] == 1
    assert strong["supporting_text"]

    # No report before a human decision.
    assert client.get(f"/screenings/{run['id']}/report").status_code == 409

    # Hiring managers may not record the decision; the recruiter owns it.
    r = client.post(f"/screenings/{run['id']}/review", headers=headers_for("hiring_manager"),
                    json={"action": "accept", "final_decision": "interview", "rationale": "Looks fine"})
    assert r.status_code == 403

    # The recruiter records the final decision; original AI recommendation is preserved.
    rec = client.get(f"/screenings/{run['id']}").json()["ai_recommendation"]["code"]
    r = client.post(f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
                    json={"action": "override", "final_decision": "interview",
                          "rationale": "Evidence inspected; moving to interview."})
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["status"] == "completed"
    assert result["human_decision"]["final_decision"] == "interview"
    assert result["human_decision"]["original_recommendation"] == rec
    assert result["human_decision"]["is_override"] is True

    report = client.get(f"/screenings/{run['id']}/report")
    assert report.status_code == 200
    body = report.json()
    assert body["human_decision"]["rationale"]
    assert body["human_decision"]["final_decision"] == "interview"
    assert body["configuration"]["prompt_version"]
    assert body["assessments"]


def test_review_without_advice_choice_records_action_from_recommendation(client, headers_for):
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("candidate.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()

    response = client.post(
        f"/screenings/{run['id']}/review",
        headers=headers_for("recruiter"),
        json={"final_decision": "shortlist", "rationale": "Evidence reviewed."},
    )

    assert response.status_code == 200, response.text
    expected_action = (
        "accept" if run["ai_recommendation"]["code"] == "supports_progress" else "override"
    )
    assert response.json()["human_decision"]["action"] == expected_action
    assert response.json()["human_decision"]["is_override"] is (expected_action == "override")


def test_recruiter_can_correct_a_recorded_decision(client, headers_for):
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("candidate.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    rejected = client.post(
        f"/screenings/{run['id']}/review",
        headers=headers_for("recruiter"),
        json={"action": "accept", "final_decision": "reject", "rationale": "Initial review."},
    )
    assert rejected.status_code == 200, rejected.text
    original_recommendation = rejected.json()["human_decision"]["original_recommendation"]

    denied = client.put(
        f"/screenings/{run['id']}/decision",
        headers=headers_for("hr_operations"),
        json={"final_decision": "interview", "rationale": "Correction after evidence review."},
    )
    assert denied.status_code == 403

    corrected = client.put(
        f"/screenings/{run['id']}/decision",
        headers=headers_for("recruiter"),
        json={"final_decision": "interview", "rationale": "Evidence supports an interview."},
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["human_decision"]["final_decision"] == "interview"
    assert corrected.json()["human_decision"]["original_recommendation"] == original_recommendation
    expected_action = (
        "accept"
        if original_recommendation == "supports_progress"
        and corrected.json()["human_decision"]["final_decision"] in ("shortlist", "interview", "selected")
        else "override"
    )
    assert corrected.json()["human_decision"]["action"] == expected_action
    assert corrected.json()["application_status"] == "interview"
    assert client.get(f"/screenings/{run['id']}/report").json()["human_decision"]["final_decision"] == "interview"


def test_screening_requires_approved_criteria(client):
    r = client.post("/jobs", json=JOB)
    job = r.json()
    r = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    )
    resume = r.json()
    r = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "criteria_not_approved"


def test_review_requires_rationale_and_valid_state(client, headers_for):
    job = _approved_job(client, headers_for)
    resume = client.post(
        "/resumes/upload", files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")}
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()

    r = client.post(f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
                    json={"action": "accept", "final_decision": "interview", "rationale": "   "})
    assert r.status_code == 422

    # Hiring managers cannot record the decision.
    r = client.post(f"/screenings/{run['id']}/review", headers=headers_for("hiring_manager"),
                    json={"action": "accept", "final_decision": "interview", "rationale": "ok"})
    assert r.status_code == 403

    # A completed run cannot be reviewed twice.
    first = client.post(f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
                        json={"action": "accept", "final_decision": "interview", "rationale": "ok"})
    assert first.status_code == 200
    second = client.post(f"/screenings/{run['id']}/review", headers=headers_for("recruiter"),
                         json={"action": "override", "final_decision": "reject", "rationale": "changed"})
    assert second.status_code == 409
