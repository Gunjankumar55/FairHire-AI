"""Candidate magic-link portal: invite, consent, resume correction and requests."""
from tests.helpers import SAMPLE_RESUME, make_pdf
from app.database.models import HRCase

JOB = {
    "title": "Junior Python Backend Developer",
    "description": "Build backend services.",
    "criteria": [
        {"name": "Python", "type": "mandatory"},
        {"name": "SQL", "type": "mandatory"},
        {"name": "REST API", "type": "preferred"},
    ],
}


def _application(client, headers_for):
    job = client.post("/jobs", json=JOB).json()
    client.post(f"/jobs/{job['id']}/approve", headers=headers_for("hiring_manager"))
    upload = client.post(
        "/resumes/upload",
        files={"file": ("candidate.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
        data={"job_id": str(job["id"])},
    )
    assert upload.status_code == 201, upload.text
    pending = client.get(f"/resumes/pending-screening?job_id={job['id']}").json()
    assert len(pending) == 1
    return job, pending[0]


def _invite(client, application):
    response = client.post(f"/hr/cases/{application['application_id']}/invite")
    assert response.status_code == 200, response.text
    return response.json()


def test_recruiter_creates_invite_and_candidate_opens_public_portal(
    client, anon_client, headers_for
):
    job, application = _application(client, headers_for)
    invite = _invite(client, application)
    assert invite["job_title"] == job["title"]
    token = invite["url"].rsplit("/", 1)[-1]

    portal = anon_client.get(f"/portal/{token}")
    assert portal.status_code == 200, portal.text
    body = portal.json()
    assert body["job"]["title"] == JOB["title"]
    assert [row["name"] for row in body["criteria"]] == ["Python", "SQL", "REST API"]
    assert body["consent"]["status"] == "pending"
    assert body["resume"]["filename"] == "candidate.pdf"
    assert body["application_status"] == "applied"


def test_excluding_pending_application_persists_without_deleting_it(
    client, headers_for, db_session_factory
):
    job, application = _application(client, headers_for)

    excluded = client.post(
        f"/resumes/applications/{application['application_id']}/exclude-from-screening",
        headers=headers_for("recruiter"),
    )

    assert excluded.status_code == 200
    assert excluded.json() == {
        "application_id": application["application_id"],
        "excluded": True,
    }
    assert client.get(f"/resumes/pending-screening?job_id={job['id']}").json() == []

    repeated = client.post(
        f"/resumes/applications/{application['application_id']}/exclude-from-screening",
        headers=headers_for("recruiter"),
    )
    assert repeated.status_code == 200

    db = db_session_factory()
    try:
        case = db.get(HRCase, application["application_id"])
        assert case is not None
        assert case.screening_excluded is True
    finally:
        db.close()


def test_consent_can_be_granted_withdrawn_and_is_audited(client, anon_client, headers_for):
    job, application = _application(client, headers_for)
    invite = _invite(client, application)
    token = invite["url"].rsplit("/", 1)[-1]

    granted = anon_client.post(
        f"/portal/{token}/consent",
        json={"accepted": True, "policy_version": "candidate-consent-v1"},
    )
    assert granted.status_code == 200, granted.text
    assert granted.json()["status"] == "granted"

    pending = client.get(f"/resumes/pending-screening?job_id={job['id']}").json()
    assert pending[0]["consent_given"] is True
    assert pending[0]["consent_status"] == "granted"

    withdrawn = anon_client.post(f"/portal/{token}/consent", json={"accepted": False})
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "withdrawn"

    audit = client.get("/audit-logs", headers=headers_for("system_admin")).json()
    actions = {row["action"] for row in audit}
    assert "candidate.consent_granted" in actions
    assert "candidate.consent_withdrawn" in actions


def test_candidate_request_reaches_recruiter_and_can_be_resolved(
    client, anon_client, headers_for
):
    _, application = _application(client, headers_for)
    invite = _invite(client, application)
    token = invite["url"].rsplit("/", 1)[-1]

    created = anon_client.post(
        f"/portal/{token}/requests",
        json={"kind": "correction", "message": "My graduation year is wrong."},
    )
    assert created.status_code == 200, created.text

    open_rows = client.get("/hr/candidate-requests").json()
    assert len(open_rows) == 1
    assert open_rows[0]["status"] == "open"
    assert open_rows[0]["kind"] == "correction"

    resolved = client.post(
        f"/hr/candidate-requests/{open_rows[0]['id']}/resolve",
        json={"note": "Corrected with the candidate."},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"

    assert client.get("/hr/candidate-requests").json() == []
    all_rows = client.get("/hr/candidate-requests?status=all").json()
    assert all_rows[0]["status"] == "resolved"


def test_candidate_can_replace_resume_before_screening(client, anon_client, headers_for):
    job, application = _application(client, headers_for)
    invite = _invite(client, application)
    token = invite["url"].rsplit("/", 1)[-1]

    replacement = make_pdf([SAMPLE_RESUME + "\nAdditional project: built a billing API."])
    response = anon_client.post(
        f"/portal/{token}/resume",
        files={"file": ("corrected.pdf", replacement, "application/pdf")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["filename"] == "corrected.pdf"
    assert body["source"] == "candidate_upload"

    pending = client.get(f"/resumes/pending-screening?job_id={job['id']}")
    assert pending.status_code == 200
    assert pending.json()[0]["resume_source"] == "candidate_upload"


def test_invalid_or_revoked_invite_is_rejected(anon_client, client, headers_for):
    assert anon_client.get("/portal/not-a-real-token").status_code == 404

    _, application = _application(client, headers_for)
    first = _invite(client, application)
    first_token = first["url"].rsplit("/", 1)[-1]
    _invite(client, application)  # a new link revokes the previous one

    revoked = anon_client.get(f"/portal/{first_token}")
    assert revoked.status_code == 404
    assert revoked.json()["detail"]["code"] == "invite_not_found"
