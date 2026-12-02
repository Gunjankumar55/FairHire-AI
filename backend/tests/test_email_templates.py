import pytest

from app.core.config import settings
from app.services.communication import draft_candidate_email


@pytest.mark.parametrize(
    ("decision", "expected_subject", "expected_body"),
    [
        ("reject", "Update on your application", "will not be moving forward"),
        ("selected", "Congratulations on your selection", "formal offer details"),
        ("shortlist", "Shortlisted for the next stage", "next stage of our process"),
        ("interview", "Interview invitation", "confirm the date, time"),
        ("hold", "Update on your application", "currently on hold"),
    ],
)
def test_candidate_email_templates_match_the_recorded_decision(
    monkeypatch, decision, expected_subject, expected_body
):
    monkeypatch.setattr(settings, "llm_provider", "fake")

    draft = draft_candidate_email(
        job_title="Java Developer",
        decision=decision,
        candidate_name="Test Candidate",
        recruiter_name="Test Recruiter",
    )

    assert expected_subject in draft["subject"]
    assert expected_body in draft["body"]
    assert "Dear Test Candidate," in draft["body"]
    assert "Best regards,\nTest Recruiter" in draft["body"]
    assert draft["source"] == "template"
