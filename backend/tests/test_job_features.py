"""Per-job pipeline, bulk upload, profile links, delete, audit scope and model summary."""
from tests.helpers import SAMPLE_RESUME, make_pdf

JOB = {
    "title": "Backend Developer",
    "criteria": [
        {"name": "Python", "type": "mandatory"},
        {"name": "SQL", "type": "mandatory"},
        {"name": "REST API", "type": "preferred"},
    ],
}

RESUME_WITH_LINKS = SAMPLE_RESUME + """
Contact
github.com/aarav-dev
linkedin.com/in/aarav-dev
https://aarav.example.dev
"""


def _job(client, headers_for, approve=True):
    job = client.post("/jobs", json=JOB).json()
    if approve:
        client.post(f"/jobs/{job['id']}/approve", headers=headers_for("hiring_manager"))
    return job


def test_bulk_upload_keeps_good_files_and_reports_bad_ones(client):
    r = client.post(
        "/resumes/upload-batch",
        files=[
            ("files", ("candidate_a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")),
            ("files", ("broken.pdf", b"not a pdf", "application/pdf")),
            ("files", ("candidate_b.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")),
        ],
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["total"] == 3
    assert len(body["uploaded"]) == 2
    assert len(body["failed"]) == 1
    assert body["failed"][0]["code"] == "not_pdf"


def test_profile_links_are_extracted_from_resume_text(client):
    r = client.post(
        "/resumes/upload",
        files={"file": ("aarav.pdf", make_pdf([RESUME_WITH_LINKS]), "application/pdf")},
    )
    assert r.status_code == 201, r.text
    links = r.json()["links"]
    kinds = {link["type"] for link in links}
    assert {"github", "linkedin", "portfolio"} <= kinds
    assert all(link["url"].startswith("http") for link in links)


def test_job_pipeline_tracks_stage_and_human_decision(client, headers_for):
    job = _job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()

    pipeline = client.get(f"/jobs/{job['id']}/pipeline").json()
    assert pipeline["total_candidates"] == 1
    assert pipeline["candidates"][0]["stage"] == "awaiting_review"
    assert pipeline["counts"]["awaiting_review"] == 1
    assert pipeline["criteria"]

    client.post(
        f"/screenings/{run['id']}/review",
        headers=headers_for("recruiter"),
        json={"action": "accept", "final_decision": "interview", "rationale": "Evidence checked."},
    )
    pipeline = client.get(f"/jobs/{job['id']}/pipeline").json()
    assert pipeline["candidates"][0]["stage"] == "interview"
    assert pipeline["candidates"][0]["decision"] == "interview"
    assert pipeline["candidates"][0]["reviewer_name"]


def test_model_conclusion_is_advisory_and_present(client, headers_for):
    job = _job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    recommendation = run["ai_recommendation"]
    assert recommendation["is_hiring_decision"] is False
    assert recommendation["conclusion_is_advisory"] is True
    assert recommendation["model_conclusion"]


def test_recruiter_can_delete_job_and_its_runs(client, headers_for):
    job = _job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]})

    r = client.delete(f"/jobs/{job['id']}")
    assert r.status_code == 204
    assert client.get(f"/jobs/{job['id']}").status_code == 404
    assert client.get(f"/jobs/{job['id']}/pipeline").status_code == 404
    # The resume itself stays available in the candidate library.
    assert client.get(f"/resumes/{resume['id']}").status_code == 200


def test_hiring_manager_cannot_delete_job(client, headers_for):
    job = _job(client, headers_for)
    r = client.delete(f"/jobs/{job['id']}", headers=headers_for("hiring_manager"))
    assert r.status_code == 403


def test_audit_log_is_role_scoped_for_final_decisions(client, headers_for):
    job = _job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    client.post(
        f"/screenings/{run['id']}/review",
        headers=headers_for("recruiter"),
        json={"action": "override", "final_decision": "shortlist", "rationale": "Evidence checked."},
    )

    recruiter_actions = {e["action"] for e in client.get(
        "/audit-logs", headers=headers_for("hiring_manager")).json()}
    assert "job.create" in recruiter_actions
    decision_actions = {
        e["action"] for e in client.get("/audit-logs", headers=headers_for("recruiter")).json()
    }
    assert "screening.override" in decision_actions
    assert "screening.override" not in recruiter_actions
    compliance_actions = {
        e["action"] for e in client.get("/audit-logs", headers=headers_for("compliance")).json()
    }
    assert "screening.override" in compliance_actions
    assert "job.create" in recruiter_actions
