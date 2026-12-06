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
leetcode.com/u/aarav-dev
aarav@example.dev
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
            ("files", ("candidate_b.pdf", make_pdf([SAMPLE_RESUME + "\nAdditional project experience."]), "application/pdf")),
        ],
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["total"] == 3
    assert len(body["uploaded"]) == 2
    assert len(body["failed"]) == 1
    assert body["failed"][0]["code"] == "not_pdf"


def test_bulk_upload_reports_duplicates_without_dropping_other_files(client):
    duplicate_pdf = make_pdf([SAMPLE_RESUME])
    new_pdf = make_pdf([SAMPLE_RESUME + "\nAdditional project experience."])
    response = client.post(
        "/resumes/upload-batch",
        files=[
            ("files", ("candidate.pdf", duplicate_pdf, "application/pdf")),
            ("files", ("candidate-copy.pdf", duplicate_pdf, "application/pdf")),
            ("files", ("another-candidate.pdf", new_pdf, "application/pdf")),
        ],
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["total"] == 3
    assert len(body["uploaded"]) == 2
    assert len(body["failed"]) == 1
    assert body["failed"][0]["code"] == "duplicate_resume"
    assert body["failed"][0]["filename"] == "candidate-copy.pdf"
    assert "already exists in the candidate library" in body["failed"][0]["message"]


def test_profile_links_are_extracted_from_resume_text(client):
    r = client.post(
        "/resumes/upload",
        files={"file": ("aarav.pdf", make_pdf([RESUME_WITH_LINKS]), "application/pdf")},
    )
    assert r.status_code == 201, r.text
    links = r.json()["links"]
    kinds = {link["type"] for link in links}
    assert {"github", "linkedin", "leetcode", "portfolio"} <= kinds
    assert all(link["url"].startswith("http") for link in links)
    # The domain part of an e-mail address is not a portfolio link.
    assert "https://example.dev" not in {link["url"] for link in links}


def test_degree_abbreviation_is_not_extracted_as_portfolio(client):
    response = client.post(
        "/resumes/upload",
        files={"file": ("candidate.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    )

    assert response.status_code == 201, response.text
    assert response.json()["links"] == []


def test_job_details_edit_retains_approval(client, headers_for):
    job = _job(client, headers_for)
    current = client.get(f"/jobs/{job['id']}").json()
    payload = {
        "title": current["title"],
        "description": "Updated role description without changing the approved criteria.",
        "responsibilities": current["responsibilities"],
        "required_skills": current["required_skills"],
        "preferred_skills": current["preferred_skills"],
        "experience_requirements": current["experience_requirements"],
        "certifications": current["certifications"],
        "criteria": [
            {"name": c["name"], "type": c["type"], "description": c["description"], "weight": c["weight"]}
            for c in current["criteria"]
        ],
    }
    r = client.put(f"/jobs/{job['id']}", json=payload)
    assert r.status_code == 200, r.text
    updated = r.json()
    assert updated["description"] == payload["description"]
    assert updated["version"] == "1.1"
    assert updated["approval_status"] == "approved"
    assert updated["approved_by"]
    assert all(c["job_version"] == "1.1" for c in updated["criteria"])
    assert all(c["job_version"] == "1.1" for c in updated["approved_criteria"])

    unchanged = client.put(f"/jobs/{job['id']}", json=payload)
    assert unchanged.status_code == 200, unchanged.text
    assert unchanged.json()["version"] == "1.1"


def test_noop_criteria_revision_keeps_version_and_approval(client, headers_for):
    job = _job(client, headers_for)
    current = client.get(f"/jobs/{job['id']}").json()
    response = client.put(
        f"/jobs/{job['id']}/criteria",
        json={
            "criteria": [
                {"name": c["name"], "type": c["type"], "description": c["description"], "weight": c["weight"]}
                for c in current["criteria"]
            ]
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["version"] == "1.0"
    assert response.json()["approval_status"] == "approved"


def test_revision_invalidates_approval_and_preserves_run_criteria_snapshot(client, headers_for):
    job = _job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    original_description = run["job"]["criteria"][0]["description"]

    current = client.get(f"/jobs/{job['id']}").json()
    details_payload = {
        "title": current["title"],
        "description": "Small job-description update.",
        "responsibilities": current["responsibilities"],
        "required_skills": current["required_skills"],
        "preferred_skills": current["preferred_skills"],
        "experience_requirements": current["experience_requirements"],
        "certifications": current["certifications"],
        "criteria": [
            {"name": c["name"], "type": c["type"], "description": c["description"], "weight": c["weight"]}
            for c in current["criteria"]
        ],
    }
    minor_update = client.put(f"/jobs/{job['id']}", json=details_payload)
    assert minor_update.status_code == 200, minor_update.text
    assert minor_update.json()["version"] == "1.1"
    assert minor_update.json()["approval_status"] == "approved"

    current = minor_update.json()
    criteria = [
        {"name": c["name"], "type": c["type"], "description": c["description"], "weight": c["weight"]}
        for c in current["criteria"]
    ]
    criteria[0]["description"] = "Updated evidence definition."
    payload = {
        "title": current["title"],
        "description": "Job details updated along with screening criteria.",
        "responsibilities": current["responsibilities"],
        "required_skills": current["required_skills"],
        "preferred_skills": current["preferred_skills"],
        "experience_requirements": current["experience_requirements"],
        "certifications": current["certifications"],
        "criteria": criteria,
    }
    revised = client.put(f"/jobs/{job['id']}", json=payload)
    assert revised.status_code == 200, revised.text
    body = revised.json()
    assert body["version"] == "2.0"
    assert body["approval_status"] == "pending"
    assert body["approved_by"] is None
    assert body["approved_at"] is None

    historical = client.get(f"/screenings/{run['id']}").json()
    assert historical["criteria_version"] == "1.0"
    assert historical["job"]["criteria_version"] == "1.0"
    assert historical["job"]["criteria"][0]["description"] == original_description
    assert historical["job"]["current_job_version"] == "2.0"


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


def test_unapproved_job_pipeline_exposes_full_review_context(client, headers_for):
    payload = {
        "title": "Platform Engineer",
        "description": "Build reliable services for internal product teams.",
        "responsibilities": "Design, implement and maintain backend services.",
        "required_skills": "Python, SQL",
        "preferred_skills": "Kubernetes",
        "experience_requirements": "Two years building production software.",
        "certifications": "None required.",
        "criteria": [
            {
                "name": "Python service development",
                "type": "mandatory",
                "description": "Build and test maintainable Python services.",
                "weight": 2,
            },
            {
                "name": "SQL data handling",
                "type": "mandatory",
                "description": "Write correct queries and work with relational data.",
                "weight": 1.5,
            },
            {
                "name": "Container deployment",
                "type": "preferred",
                "description": "Explain a containerized service deployment.",
                "weight": 1,
            },
        ],
    }
    created = client.post("/jobs", json=payload)
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]

    pipeline = client.get(f"/jobs/{job_id}/pipeline").json()

    assert pipeline["job"]["approval_status"] == "pending"
    for field in (
        "description",
        "responsibilities",
        "required_skills",
        "preferred_skills",
        "experience_requirements",
        "certifications",
    ):
        assert pipeline["job"][field] == payload[field]
    assert [item["description"] for item in pipeline["criteria"]] == [
        item["description"] for item in payload["criteria"]
    ]

    approved = client.post(
        f"/jobs/{job_id}/approve",
        headers=headers_for("hiring_manager"),
    )
    assert approved.status_code == 200
    assert client.get(f"/jobs/{job_id}/pipeline").json()["job"]["approval_status"] == "approved"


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


def test_full_audit_view_is_admin_only_and_other_roles_can_export_their_activity(client, headers_for):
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

    for role in ("recruiter", "hiring_manager", "hr_operations"):
        assert client.get("/audit-logs", headers=headers_for(role)).status_code == 403

    admin_rows = client.get("/audit-logs", headers=headers_for("system_admin"))
    assert admin_rows.status_code == 200
    assert any(event["action"] == "screening.override" for event in admin_rows.json())
    assert all(event["created_at_ist"].endswith("IST") for event in admin_rows.json())

    recruiter_export = client.get("/audit-logs/export", headers=headers_for("recruiter"))
    assert recruiter_export.status_code == 200
    assert "Timestamp (IST)" in recruiter_export.text
    assert "Screening Override" in recruiter_export.text
    assert "Criteria approved" not in recruiter_export.text
    assert "AI model" not in recruiter_export.text


def test_recruiter_and_hr_can_close_and_reopen_job(client, headers_for):
    job = _job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()

    closed = client.post(f"/jobs/{job['id']}/close", headers=headers_for("recruiter"))
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"

    blocked_upload = client.post(
        "/resumes/upload",
        files={"file": ("b.pdf", make_pdf([SAMPLE_RESUME + "\nExtra line."]), "application/pdf")},
        data={"job_id": str(job["id"])},
    )
    assert blocked_upload.status_code == 409
    assert blocked_upload.json()["detail"]["code"] == "job_closed"

    blocked_screening = client.post(
        "/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}
    )
    assert blocked_screening.status_code == 409
    assert blocked_screening.json()["detail"]["code"] == "job_closed"

    reopened = client.post(f"/jobs/{job['id']}/reopen", headers=headers_for("hr_operations"))
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "active"

    started = client.post(
        "/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}
    )
    assert started.status_code == 201, started.text


def test_hiring_manager_cannot_close_job(client, headers_for):
    job = _job(client, headers_for)
    response = client.post(
        f"/jobs/{job['id']}/close", headers=headers_for("hiring_manager")
    )
    assert response.status_code == 403


def test_recruiter_can_delete_one_candidate_application(client, headers_for):
    job = _job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post(
        "/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}
    ).json()

    deleted = client.delete(f"/screenings/{run['id']}", headers=headers_for("recruiter"))
    assert deleted.status_code == 204, deleted.text
    assert client.get(f"/screenings/{run['id']}").status_code == 404
    assert client.get(f"/resumes/{resume['id']}").status_code == 200
    pipeline = client.get(f"/jobs/{job['id']}/pipeline").json()
    assert pipeline["total_candidates"] == 0


def test_hiring_manager_cannot_delete_candidate(client, headers_for):
    job = _job(client, headers_for)
    resume = client.post(
        "/resumes/upload",
        files={"file": ("a.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post(
        "/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}
    ).json()

    response = client.delete(
        f"/screenings/{run['id']}", headers=headers_for("hiring_manager")
    )
    assert response.status_code == 403
