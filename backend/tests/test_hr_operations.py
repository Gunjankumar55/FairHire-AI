from app.services import mail_delivery
from tests.helpers import SAMPLE_RESUME, make_pdf


JOB = {
    "title": "Product Analyst",
    "criteria": [
        {"name": "SQL", "type": "mandatory"},
        {"name": "Research", "type": "mandatory"},
        {"name": "Communication", "type": "preferred"},
    ],
}


def _application(client, headers_for, decision):
    job = client.post("/jobs", json=JOB).json()
    approved = client.post(f"/jobs/{job['id']}/approve", headers=headers_for("hiring_manager"))
    assert approved.status_code == 200
    resume = client.post(
        "/resumes/upload",
        files={"file": ("person.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
    ).json()
    run = client.post("/screenings", json={"job_id": job["id"], "resume_id": resume["id"]}).json()
    reviewed = client.post(
        f"/screenings/{run['id']}/review",
        headers=headers_for("recruiter"),
        json={"action": "accept", "final_decision": decision, "rationale": "Human review completed."},
    )
    assert reviewed.status_code == 200, reviewed.text
    case = next(row for row in client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()["cases"]
                if row["screening_id"] == run["id"])
    return job, run, case


def _capture_simulated_delivery(monkeypatch, sent):
    def capture(recipient, subject, body, attachments=None):
        sent.append((recipient, subject, body))
        return {
            "delivery_mode": "simulated",
            "attachments": [name for name, _data, _subtype in attachments or []],
        }

    monkeypatch.setattr(mail_delivery, "simulate_email", capture)


def test_job_upload_creates_applied_application_before_screening(client, headers_for):
    job = client.post("/jobs", json=JOB).json()
    assert client.post(f"/jobs/{job['id']}/approve", headers=headers_for("hiring_manager")).status_code == 200
    resume = client.post(
        "/resumes/upload",
        files={"file": ("person.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
        data={"job_id": str(job["id"])},
    )
    assert resume.status_code == 201, resume.text

    before_screening = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    application = next(row for row in before_screening["cases"] if row["screening_id"] is None)
    assert application["application_status"] == "applied"
    pending = client.get(f"/resumes/pending-screening?job_id={job['id']}", headers=headers_for("recruiter"))
    assert pending.status_code == 200
    assert pending.json()[0]["resume_id"] == resume.json()["id"]
    assert pending.json()[0]["parse_status"] == "parsed"
    assert pending.json()[0]["page_count"] == resume.json()["page_count"]

    screened = client.post(
        "/screenings",
        json={"job_id": job["id"], "resume_id": resume.json()["id"]},
    )
    assert screened.status_code == 201, screened.text
    after_screening = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    linked_application = next(row for row in after_screening["cases"] if row["id"] == application["id"])
    assert linked_application["screening_id"] == screened.json()["id"]
    assert linked_application["application_status"] == "screening"


def test_job_upload_rejects_applications_for_unapproved_jobs(client):
    job = client.post("/jobs", json=JOB).json()
    response = client.post(
        "/resumes/upload",
        files={"file": ("person.pdf", make_pdf([SAMPLE_RESUME]), "application/pdf")},
        data={"job_id": str(job["id"])},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "criteria_not_approved"


def test_hr_role_can_schedule_and_send_interview_but_cannot_select(
    client, headers_for, monkeypatch
):
    sent = []
    _capture_simulated_delivery(monkeypatch, sent)
    job, run, case = _application(client, headers_for, "interview")
    assert case["application_status"] == "interview"
    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    assert dashboard["counts"]["pending_interviews"] == 1
    decision_case = next(row for row in dashboard["cases"] if row["id"] == case["id"])
    assert decision_case["decision_details"]["type"] == "interview"
    assert decision_case["decision_details"]["recorded_at"]
    assert client.get("/hr/dashboard", headers=headers_for("recruiter")).status_code == 403

    denied = client.post(
        f"/screenings/{run['id']}/review",
        headers=headers_for("hr_operations"),
        json={"action": "accept", "final_decision": "selected", "rationale": "HR attempt."},
    )
    assert denied.status_code == 403

    scheduled = client.put(
        f"/hr/cases/{case['id']}/interview",
        headers=headers_for("hr_operations"),
        json={
            "scheduled_at": "2026-12-01T10:00:00+05:30",
            "mode": "video",
            "interviewer": "Hiring Panel",
            "recipient": "candidate@example.test",
        },
    )
    assert scheduled.status_code == 200, scheduled.text
    invitation_preview = client.post(
        f"/hr/cases/{case['id']}/interview/preview",
        headers=headers_for("hr_operations"),
        json={
            "scheduled_at": "2026-12-01T10:00:00+05:30",
            "mode": "video",
            "interviewer": "Hiring Panel",
            "recipient": "candidate@example.test",
        },
    )
    assert invitation_preview.status_code == 200, invitation_preview.text
    invitation_body = invitation_preview.json()["body"]
    assert invitation_preview.json()["source"] == "template"
    assert "Position: Product Analyst" in invitation_body
    assert "Date: Tuesday, 01 December 2026" in invitation_body
    assert "Time: 10:00 AM IST" in invitation_body
    assert "Interview Mode: Video Conference" in invitation_body
    assert "Interviewer: Hiring Panel" in invitation_body
    assert "CONFIRMATION OF ATTENDANCE" in invitation_body
    assert "video-conferencing link and joining instructions" in invitation_body
    edited_subject = "Interview invitation - Product Analyst (confirmed)"
    edited_body = invitation_preview.json()["body"] + "\nPlease join five minutes early."
    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    assert dashboard["counts"]["pending_interviews"] == 1
    sent_response = client.post(
        f"/hr/cases/{case['id']}/interview/invite",
        headers=headers_for("hr_operations"),
        json={"subject": edited_subject, "body": edited_body},
    )
    assert sent_response.status_code == 200, sent_response.text
    assert sent_response.json()["sent"] is True
    assert sent_response.json()["delivery_mode"] == "simulated"
    assert sent_response.json()["case"]["interview"]["delivery_mode"] == "simulated"
    assert sent[0][0] == "candidate@example.test"
    assert sent[0][1] == edited_subject
    assert sent[0][2] == edited_body
    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    assert dashboard["counts"]["pending_interviews"] == 0
    completed_interview = next(row for row in dashboard["cases"] if row["id"] == case["id"])
    assert completed_interview["decision_details"]["type"] == "interview"
    assert completed_interview["interview"]["invitation_sent_at"]
    outbox = client.get("/hr/outbox", headers=headers_for("hr_operations")).json()
    assert outbox[0]["kind"] == "interview_invitation"
    assert outbox[0]["delivery_mode"] == "simulated"
    assert outbox[0]["body"] == edited_body

    pipeline = client.get(f"/jobs/{job['id']}/pipeline").json()
    row = next(item for item in pipeline["candidates"] if item["screening_id"] == run["id"])
    assert row["application_status"] == "interview"


def test_selected_candidate_documents_offer_approval_and_onboarding(
    client, headers_for, monkeypatch
):
    sent = []
    _capture_simulated_delivery(monkeypatch, sent)
    job, run, case = _application(client, headers_for, "selected")
    assert case["application_status"] == "selected"
    assert case["decision_details"]["type"] == "selected"
    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    assert dashboard["counts"]["selected_candidates"] == 1
    assert any(row["id"] == case["id"] for row in dashboard["cases"])
    assert {doc["type"] for doc in case["documents"]} == {"pan", "aadhaar", "education", "experience"}

    requested = client.post(
        f"/hr/cases/{case['id']}/documents/request",
        headers=headers_for("hr_operations"),
        params={"recipient": "candidate@example.test"},
    )
    assert requested.status_code == 200, requested.text
    assert requested.json()["delivery_mode"] == "simulated"
    assert set(requested.json()["requested_documents"]) == {
        "pan", "aadhaar", "education", "experience",
    }
    requested_case = requested.json()["case"]
    assert all(row["required"] for row in requested_case["documents"])
    assert all(row["request_sent_at"] for row in requested_case["documents"])
    assert all(label in sent[-1][2] for label in (
        "PAN", "Aadhaar", "Educational certificates", "Experience letters",
    ))
    assert "secure document-submission channel" in sent[-1][2]
    outbox = client.get("/hr/outbox", headers=headers_for("hr_operations")).json()
    assert outbox[0]["kind"] == "document_request"
    assert len(outbox) == 1
    document = next(doc for doc in case["documents"] if doc["type"] == "education")

    submitted = client.patch(
        f"/hr/cases/{case['id']}/documents/{document['id']}",
        headers=headers_for("hr_operations"),
        json={"status": "submitted"},
    )
    assert submitted.status_code == 200
    rejected = client.patch(
        f"/hr/cases/{case['id']}/documents/{document['id']}",
        headers=headers_for("hr_operations"),
        json={"status": "rejected", "rejection_reason": "Image is unreadable."},
    )
    assert rejected.status_code == 200
    verified_without_resubmission = client.patch(
        f"/hr/cases/{case['id']}/documents/{document['id']}",
        headers=headers_for("hr_operations"),
        json={"status": "verified"},
    )
    assert verified_without_resubmission.status_code == 409
    for status in ("submitted", "verified"):
        update = client.patch(
            f"/hr/cases/{case['id']}/documents/{document['id']}",
            headers=headers_for("hr_operations"),
            json={"status": status},
        )
        assert update.status_code == 200, update.text

    terms = {
        "start_date": "2027-01-15",
        "employment_type": "Full-time",
        "location": "Bengaluru",
        "compensation": "As agreed in the approved compensation plan",
        "department": "Product",
        "reporting_manager": "Asha Sharma",
        "acceptance_deadline": "2026-12-31",
        "company_email": "careers@fairhire.example",
        "company_website": "https://fairhire.example",
    }
    basic_preview = client.post(
        f"/hr/cases/{case['id']}/offer/preview",
        headers=headers_for("hr_operations"),
        json={key: terms[key] for key in (
            "start_date", "employment_type", "location", "compensation",
        )},
    )
    assert basic_preview.status_code == 200
    for optional_label in (
        "Department:", "Reporting To:", "on or before", "careers@fairhire.example",
    ):
        assert optional_label not in basic_preview.json()["body"]

    preview = client.post(
        f"/hr/cases/{case['id']}/offer/preview",
        headers=headers_for("hr_operations"),
        json=terms,
    )
    assert preview.status_code == 200
    assert preview.json()["subject"] == "Offer of Employment | Product Analyst"
    assert "Product Analyst" in preview.json()["body"]
    assert "POSITION DETAILS" in preview.json()["body"]
    assert "- Annual Compensation:" in preview.json()["body"]
    assert "- Department: Product" in preview.json()["body"]
    assert "- Reporting To: Asha Sharma" in preview.json()["body"]
    assert "on or before 31 December 2026" in preview.json()["body"]
    assert "careers@fairhire.example" in preview.json()["body"]
    assert "https://fairhire.example" in preview.json()["body"]
    draft = client.put(
        f"/hr/cases/{case['id']}/offer/draft",
        headers=headers_for("hr_operations"),
        json={**terms, **preview.json()},
    )
    assert draft.status_code == 200
    saved_offer = draft.json()["offer"]
    assert saved_offer["details"]["reporting_manager"] == "Asha Sharma"
    pending = client.get("/hr/approvals", headers=headers_for("hiring_manager"))
    assert pending.status_code == 200
    pending_row = next(row for row in pending.json() if row["id"] == case["id"])
    assert pending_row["approval_urgency"]["tone"] == "green"
    assert pending_row["approval_urgency"]["label"] == "New"

    unapproved_send = client.post(
        f"/hr/cases/{case['id']}/offer/send",
        headers=headers_for("hr_operations"),
        params={"recipient": "candidate@example.test"},
    )
    assert unapproved_send.status_code == 409
    approved = client.post(
        f"/hr/cases/{case['id']}/offer/approve",
        headers=headers_for("hiring_manager"),
        json={"decision": "approve", "note": "Terms checked."},
    )
    assert approved.status_code == 200, approved.text
    offer_sent = client.post(
        f"/hr/cases/{case['id']}/offer/send",
        headers=headers_for("hr_operations"),
        params={"recipient": "candidate@example.test"},
    )
    assert offer_sent.status_code == 200, offer_sent.text
    assert offer_sent.json()["delivery_mode"] == "simulated"
    assert offer_sent.json()["case"]["offer"]["delivery_mode"] == "simulated"
    assert offer_sent.json()["case"]["application_status"] == "onboarding"
    assert offer_sent.json()["outbox_message"]["kind"] == "offer"
    attachment = offer_sent.json()["outbox_message"]["attachment"]
    assert attachment["filename"].endswith(".pdf")
    assert attachment["size_bytes"] > 1000
    message_id = offer_sent.json()["outbox_message"]["id"]
    stored_pdf = client.get(
        f"/hr/outbox/{message_id}/attachment", headers=headers_for("hr_operations")
    )
    assert stored_pdf.status_code == 200
    assert stored_pdf.headers["content-type"] == "application/pdf"
    assert stored_pdf.content.startswith(b"%PDF")
    import pymupdf
    document = pymupdf.open(stream=stored_pdf.content, filetype="pdf")
    pdf_text = "".join(page.get_text() for page in document)
    document.close()
    assert "Offer of Employment | Product Analyst" in pdf_text
    assert "Product Analyst" in pdf_text
    download_pdf = client.get(
        f"/hr/outbox/{message_id}/attachment",
        params={"download": "true"},
        headers=headers_for("hr_operations"),
    )
    assert download_pdf.status_code == 200
    assert "attachment" in download_pdf.headers["content-disposition"]

    incomplete = client.post(
        f"/hr/cases/{case['id']}/joining-letter/preview",
        headers=headers_for("hr_operations"),
    )
    assert incomplete.status_code == 409
    onboarding = client.put(
        f"/hr/cases/{case['id']}/onboarding",
        headers=headers_for("hr_operations"),
        json={
            "offer_response": "accepted",
            "background_status": "pending",
            "bank_details_received": False,
            "joining_date": "2027-01-15",
        },
    )
    assert onboarding.status_code == 200, onboarding.text
    joining = client.post(
        f"/hr/cases/{case['id']}/joining-letter/preview",
        headers=headers_for("hr_operations"),
    )
    assert joining.status_code == 200
    assert "Joining Details" in joining.json()["subject"]
    assert "Do not send identity or bank documents by email." in joining.json()["body"]
    saved_joining = client.put(
        f"/hr/cases/{case['id']}/joining-letter/draft",
        headers=headers_for("hr_operations"),
        json=joining.json(),
    )
    assert saved_joining.status_code == 200
    approval = client.post(
        f"/hr/cases/{case['id']}/joining-letter/approve",
        headers=headers_for("hiring_manager"),
        json={"decision": "approve", "note": "Joining details checked."},
    )
    assert approval.status_code == 200
    joining_sent = client.post(
        f"/hr/cases/{case['id']}/joining-letter/send",
        headers=headers_for("hr_operations"),
        params={"recipient": "candidate@example.test"},
    )
    assert joining_sent.status_code == 200
    assert joining_sent.json()["delivery_mode"] == "simulated"
    assert joining_sent.json()["case"]["onboarding"]["joining_delivery_mode"] == "simulated"
    assert joining_sent.json()["outbox_message"]["kind"] == "joining_letter"

    marked_joined = client.put(
        f"/hr/cases/{case['id']}/onboarding",
        headers=headers_for("hr_operations"),
        json={
            "offer_response": "accepted",
            "background_status": "clear",
            "bank_details_received": True,
            "joining_date": "2027-01-15",
            "joined": True,
        },
    )
    assert marked_joined.status_code == 200
    assert marked_joined.json()["application_status"] == "joined"
    pipeline = client.get(f"/jobs/{job['id']}/pipeline").json()
    candidate = next(row for row in pipeline["candidates"] if row["screening_id"] == run["id"])
    assert candidate["application_status"] == "joined"
    assert len(sent) == 3


def test_deleting_job_removes_hr_applications_and_their_documents(client, headers_for):
    job, run, case = _application(client, headers_for, "selected")
    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    assert any(row["id"] == case["id"] for row in dashboard["cases"])

    deleted = client.delete(f"/jobs/{job['id']}", headers=headers_for("recruiter"))
    assert deleted.status_code == 204

    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    assert not any(row["id"] == case["id"] for row in dashboard["cases"])
    assert not any(row["job_title"] == job["title"] for row in dashboard["cases"])


def test_hr_messages_are_simulated_without_smtp_configuration(client, headers_for):
    job, run, case = _application(client, headers_for, "interview")
    scheduled = client.put(
        f"/hr/cases/{case['id']}/interview",
        headers=headers_for("hr_operations"),
        json={
            "scheduled_at": "2026-12-01T10:00:00+05:30",
            "mode": "phone",
            "interviewer": "Hiring Panel",
            "recipient": "candidate@example.test",
        },
    )
    assert scheduled.status_code == 200
    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations"))
    assert dashboard.status_code == 200
    assert dashboard.json()["delivery_mode"] == "simulated"
    assert dashboard.json()["counts"]["pending_interviews"] == 1
    response = client.post(
        f"/hr/cases/{case['id']}/interview/invite", headers=headers_for("hr_operations")
    )
    assert response.status_code == 200, response.text
    assert response.json()["delivery_mode"] == "simulated"


def test_hr_invitation_records_smtp_delivery_mode(client, headers_for, monkeypatch):
    _, _, case = _application(client, headers_for, "interview")
    scheduled = client.put(
        f"/hr/cases/{case['id']}/interview",
        headers=headers_for("hr_operations"),
        json={
            "scheduled_at": "2026-12-01T10:00:00+05:30",
            "mode": "video",
            "interviewer": "Hiring Panel",
            "recipient": "candidate@example.test",
        },
    )
    assert scheduled.status_code == 200
    monkeypatch.setattr(
        mail_delivery, "deliver_email",
        lambda recipient, subject, body: {"delivery_mode": "smtp"},
    )

    sent = client.post(
        f"/hr/cases/{case['id']}/interview/invite",
        headers=headers_for("hr_operations"),
    )

    assert sent.status_code == 200, sent.text
    assert sent.json()["delivery_mode"] == "smtp"
    assert sent.json()["case"]["interview"]["delivery_mode"] == "smtp"
    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    assert dashboard["counts"]["pending_interviews"] == 0


def test_hr_email_delivery_failure_does_not_mark_invitation_sent(
    client, headers_for, monkeypatch
):
    _, _, case = _application(client, headers_for, "interview")
    scheduled = client.put(
        f"/hr/cases/{case['id']}/interview",
        headers=headers_for("hr_operations"),
        json={
            "scheduled_at": "2026-12-01T10:00:00+05:30",
            "mode": "video",
            "interviewer": "Hiring Panel",
            "recipient": "candidate@example.test",
        },
    )
    assert scheduled.status_code == 200

    def fail_delivery(*_args, **_kwargs):
        raise mail_delivery.EmailDeliveryError("SMTP delivery failed.")

    monkeypatch.setattr(mail_delivery, "deliver_email", fail_delivery)
    response = client.post(
        f"/hr/cases/{case['id']}/interview/invite",
        headers=headers_for("hr_operations"),
    )

    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "email_delivery_failed"
    dashboard = client.get("/hr/dashboard", headers=headers_for("hr_operations")).json()
    saved = next(row for row in dashboard["cases"] if row["id"] == case["id"])
    assert saved["interview"]["invitation_sent_at"] is None


def test_reusable_letter_template_management_is_removed(client, headers_for):
    hr = headers_for("hr_operations")
    templates = client.get("/hr/templates", headers=hr)
    assert templates.status_code == 404
    custom = client.put(
        "/hr/templates/offer",
        headers=hr,
        json={
            "subject_template": "Custom offer - {{job_title}}",
            "body_template": "Dear {{candidate_name}}, this is a custom offer.",
        },
    )
    assert custom.status_code == 404


def test_offer_acceptance_deadline_requires_a_real_date(client, headers_for):
    _, _, case = _application(client, headers_for, "selected")
    terms = {
        "start_date": "2027-01-15",
        "employment_type": "Full-time",
        "location": "Bengaluru",
        "compensation": "As agreed",
        "acceptance_deadline": "31 December 2026",
    }
    invalid = client.post(
        f"/hr/cases/{case['id']}/offer/preview",
        headers=headers_for("hr_operations"),
        json=terms,
    )
    assert invalid.status_code == 422

    valid = client.post(
        f"/hr/cases/{case['id']}/offer/preview",
        headers=headers_for("hr_operations"),
        json={**terms, "acceptance_deadline": "2026-12-31"},
    )
    assert valid.status_code == 200, valid.text
    assert "on or before 31 December 2026" in valid.json()["body"]


def test_existing_offer_letter_schema_gets_optional_details_column(monkeypatch):
    from sqlalchemy import create_engine
    from app.database import connection

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE resumes (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, roles JSON, permissions JSON)"
        )
        conn.exec_driver_sql(
            "CREATE TABLE screening_runs (id INTEGER PRIMARY KEY, criteria_snapshot JSON, "
            "llm_metadata JSON, pipeline_stage VARCHAR(30), retrieval_candidate_k INTEGER)"
        )
        conn.exec_driver_sql(
            "CREATE TABLE assessments (id INTEGER PRIMARY KEY, "
            "contradictory_evidence BOOLEAN NOT NULL DEFAULT 0)"
        )
        conn.exec_driver_sql(
            "CREATE TABLE hr_cases (id INTEGER PRIMARY KEY, job_id INTEGER, resume_id INTEGER, "
            "screening_run_id INTEGER, offer_delivery_mode VARCHAR(20) NOT NULL DEFAULT 'simulated', "
            "joining_delivery_mode VARCHAR(20) NOT NULL DEFAULT 'simulated')"
        )
        conn.exec_driver_sql(
            "CREATE TABLE hr_interviews (id INTEGER PRIMARY KEY, "
            "delivery_mode VARCHAR(20) NOT NULL DEFAULT 'simulated')"
        )
        conn.exec_driver_sql(
            "CREATE TABLE hr_documents (id INTEGER PRIMARY KEY, "
            "delivery_mode VARCHAR(20) NOT NULL DEFAULT 'simulated')"
        )
        conn.exec_driver_sql("CREATE TABLE offer_letters (id INTEGER PRIMARY KEY)")

    monkeypatch.setattr(connection, "engine", engine)
    connection._ensure_columns()
    with engine.connect() as conn:
        columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(offer_letters)")
        }
        case_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(hr_cases)")
        }
    engine.dispose()
    assert "details" in columns
    assert "screening_excluded" in case_columns
