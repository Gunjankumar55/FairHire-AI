from app.services.assessment import FakeLLMClient, LLMError
from tests.helpers import SAMPLE_RESUME, make_pdf


JOB = {
    "title": "Product Analyst",
    "criteria": [
        {"name": "Python", "type": "mandatory"},
        {"name": "SQL", "type": "mandatory"},
        {"name": "REST API", "type": "preferred"},
    ],
}


def _approved_job(client, headers_for, title=JOB["title"]):
    payload = {**JOB, "title": title}
    job = client.post("/jobs", json=payload).json()
    approval = client.post(f"/jobs/{job['id']}/approve", headers=headers_for("hiring_manager"))
    assert approval.status_code == 200, approval.text
    return job


def _screen(client, job, label, content):
    response = client.post(
        "/resumes/upload",
        files={"file": (f"{label}.pdf", make_pdf([content]), "application/pdf")},
        data={"candidate_label": label},
    )
    assert response.status_code == 201, response.text
    run = client.post(
        "/screenings",
        json={"job_id": job["id"], "resume_id": response.json()["id"]},
    )
    assert run.status_code == 201, run.text
    return run.json()


def _params(*screening_ids):
    return [("screening_ids", screening_id) for screening_id in screening_ids]


def test_comparison_reuses_assessments_and_resume_sections_for_both_roles(client, headers_for):
    job = _approved_job(client, headers_for)
    first = _screen(client, job, "Aarav Test", SAMPLE_RESUME)
    second = _screen(
        client,
        job,
        "Mira Test",
        """Mira Test
Skills
Python, Excel
Experience
Analyzed monthly product usage and prepared SQL reports.
Projects
Created a customer feedback dashboard.
Education
B.Sc. Statistics, 2025""",
    )

    responses = []
    for role in ("recruiter", "hiring_manager"):
        response = client.get(
            f"/jobs/{job['id']}/comparison",
            headers=headers_for(role),
            params=_params(first["id"], second["id"]),
        )
        assert response.status_code == 200, response.text
        responses.append(response.json())

    comparison = responses[0]
    assert responses[1] == comparison
    assert comparison["ai_summary"]["status"] == "available"
    assert comparison["ai_summary"]["provider"] == "fake"
    assert len(comparison["ai_summary"]["candidate_summaries"]) == 2
    references = {row["candidate_reference"] for row in comparison["candidates"]}
    winner_reference = comparison["ai_summary"]["winner_reference"]
    assert winner_reference is None or winner_reference in references
    assert comparison["ai_summary"]["winner_rationale"]
    assert [row["screening_id"] for row in comparison["candidates"]] == [first["id"], second["id"]]
    assert comparison["job"]["criteria_version"] == first["criteria_version"]
    for candidate in comparison["candidates"]:
        assert {criterion["status"] for criterion in candidate["criteria"]} <= {
            "Evidenced", "Partially Evidenced", "Not Evidenced"
        }
        assert candidate["criteria"][0]["type"] == "mandatory"
        assert candidate["sections"]["education"]
        assert candidate["criteria"][0]["quote"]
        assert candidate["criteria"][0]["page_refs"] == [1]
        assert candidate["strengths"]
        assert isinstance(candidate["evidence_gaps"], list)
    assert comparison["candidates"][0]["sections"]["projects"][0]["text"].startswith("Built a student")
    assert not {"winner", "ranking", "recommendation"} & comparison.keys()


def test_comparison_keeps_evidence_pick_when_gemini_summary_is_unavailable(
    client, headers_for, monkeypatch
):
    class UnavailableLLM:
        def summarize_comparison(self, candidates):
            raise LLMError("Gemini unavailable.")

    monkeypatch.setattr("app.api.screenings.get_llm_client", lambda: UnavailableLLM())
    job = _approved_job(client, headers_for)
    first = _screen(client, job, "Aarav Test", SAMPLE_RESUME)
    second = _screen(
        client,
        job,
        "Mira Test",
        """Mira Test
Skills
Python, Excel
Experience
Analyzed monthly product usage and prepared SQL reports.
Projects
Created a customer feedback dashboard.
Education
B.Sc. Statistics, 2025""",
    )

    response = client.get(
        f"/jobs/{job['id']}/comparison",
        headers=headers_for("recruiter"),
        params=_params(first["id"], second["id"]),
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ai_summary"]["status"] == "unavailable"
    assert result["ai_summary"]["winner_reference"] == result["candidates"][0]["candidate_reference"]
    assert result["ai_summary"]["winner_rationale"]


def test_fake_comparison_summary_highlights_stronger_saved_evidence():
    summary = FakeLLMClient().summarize_comparison([
        {
            "candidate_reference": "CAND-001",
            "criteria": [
                {"name": "Python", "status": "Evidenced"},
                {"name": "SQL", "status": "Evidenced"},
            ],
        },
        {
            "candidate_reference": "CAND-002",
            "criteria": [
                {"name": "Python", "status": "Evidenced"},
                {"name": "SQL", "status": "Not Evidenced"},
            ],
        },
    ])

    assert summary.winner_reference == "CAND-001"
    assert "preferred criteria" in summary.winner_rationale


def test_fake_comparison_summary_does_not_force_a_winner_for_tied_evidence():
    candidate_data = [
        {
            "candidate_reference": reference,
            "criteria": [{"name": "Python", "status": "Evidenced"}],
        }
        for reference in ("CAND-001", "CAND-002")
    ]

    summary = FakeLLMClient().summarize_comparison(candidate_data)

    assert summary.winner_reference is None
    assert "clear distinction" in summary.winner_rationale


def test_fake_comparison_prioritizes_mandatory_evidence_over_preferred_evidence():
    candidate_data = [
        {
            "candidate_reference": "CAND-001",
            "criteria": [
                {"name": "Python", "type": "mandatory", "status": "Evidenced"},
                {"name": "SQL", "type": "preferred", "status": "Not Evidenced"},
            ],
        },
        {
            "candidate_reference": "CAND-002",
            "criteria": [
                {"name": "Python", "type": "mandatory", "status": "Not Evidenced"},
                {"name": "SQL", "type": "preferred", "status": "Evidenced"},
            ],
        },
    ]

    summary = FakeLLMClient().summarize_comparison(candidate_data)

    assert summary.winner_reference == "CAND-001"
    assert "mandatory criteria" in summary.winner_rationale


def test_fake_comparison_does_not_pick_between_conflicting_mandatory_evidence():
    candidate_data = [
        {
            "candidate_reference": "CAND-001",
            "criteria": [
                {"name": "Python", "type": "mandatory", "status": "Evidenced"},
                {"name": "SQL", "type": "mandatory", "status": "Not Evidenced"},
            ],
        },
        {
            "candidate_reference": "CAND-002",
            "criteria": [
                {"name": "Python", "type": "mandatory", "status": "Not Evidenced"},
                {"name": "SQL", "type": "mandatory", "status": "Evidenced"},
            ],
        },
    ]

    summary = FakeLLMClient().summarize_comparison(candidate_data)

    assert summary.winner_reference is None


def test_comparison_requires_exactly_two_same_job_candidates_and_allowed_roles(client, headers_for):
    job = _approved_job(client, headers_for)
    other_job = _approved_job(client, headers_for, "Data Analyst")
    first = _screen(client, job, "Aarav Test", SAMPLE_RESUME)
    second = _screen(client, job, "Mira Test", SAMPLE_RESUME.replace("Aarav", "Mira"))
    other = _screen(client, other_job, "Dev Test", SAMPLE_RESUME.replace("Aarav", "Dev"))
    url = f"/jobs/{job['id']}/comparison"

    one_candidate = client.get(url, params=_params(first["id"]))
    assert one_candidate.status_code == 422
    duplicate = client.get(url, params=_params(first["id"], first["id"]))
    assert duplicate.status_code == 422
    different_jobs = client.get(url, params=_params(first["id"], other["id"]))
    assert different_jobs.status_code == 422

    revised_criteria = [
        {"name": "Python application development", "type": "mandatory"},
        *JOB["criteria"][1:],
    ]
    revised = client.put(
        f"/jobs/{job['id']}/criteria",
        json={"criteria": revised_criteria},
    )
    assert revised.status_code == 200, revised.text
    approved = client.post(f"/jobs/{job['id']}/approve", headers=headers_for("hiring_manager"))
    assert approved.status_code == 200
    newer_run = _screen(client, job, "Sam Test", SAMPLE_RESUME.replace("Aarav", "Sam"))
    version_mismatch = client.get(url, params=_params(first["id"], newer_run["id"]))
    assert version_mismatch.status_code == 409
    assert version_mismatch.json()["detail"]["code"] == "criteria_version_mismatch"

    denied = client.get(url, headers=headers_for("hr_operations"), params=_params(first["id"], second["id"]))
    assert denied.status_code == 403
