import smtplib

import pytest

from app.core.config import settings
from app.services import mail_delivery


def _configure_smtp(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_username", "hr-user")
    monkeypatch.setattr(settings, "smtp_password", "test-password")
    monkeypatch.setattr(settings, "smtp_from", "hr@example.test")
    monkeypatch.setattr(settings, "smtp_use_ssl", False)
    monkeypatch.setattr(settings, "smtp_starttls", True)
    monkeypatch.setattr(settings, "smtp_timeout_seconds", 5)


def test_smtp_delivery_uses_tls_auth_and_message(monkeypatch):
    _configure_smtp(monkeypatch)
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            captured["connection"] = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def starttls(self, context):
            captured["tls"] = context

        def login(self, username, password):
            captured["auth"] = (username, password)

        def send_message(self, message):
            captured["message"] = message
            return {}

    monkeypatch.setattr(mail_delivery.smtplib, "SMTP", FakeSMTP)

    result = mail_delivery.deliver_email(
        "candidate@example.test", "Interview invitation", "See you soon."
    )

    assert result["delivery_mode"] == "smtp"
    assert captured["connection"] == ("smtp.example.test", 587, 5)
    assert captured["tls"] is not None
    assert captured["auth"] == ("hr-user", "test-password")
    assert str(captured["message"]["To"]) == "candidate@example.test"
    assert str(captured["message"]["From"]) == "hr@example.test"
    assert captured["message"].get_body(preferencelist=("plain",)).get_content().strip() == "See you soon."
    html_part = next(part for part in captured["message"].walk()
                     if part.get_content_type() == "text/html")
    html_content = html_part.get_content()
    assert "FairHire" in html_content
    assert "Talent Acquisition &amp; Recruitment" in html_content
    assert 'bgcolor="#e9ecff"' in html_content
    assert 'src="cid:fairhire-logo"' in html_content
    image_parts = [
        part for part in captured["message"].walk()
        if part.get_content_type() == "image/png"
    ]
    assert len(image_parts) == 1
    assert image_parts[0].get_content_disposition() == "inline"
    assert image_parts[0].get_filename() == "FairHire-AI-Logo.png"
    assert image_parts[0]["Content-ID"] == "<fairhire-logo>"


def test_smtp_delivery_failure_is_not_reported_as_simulated(monkeypatch):
    _configure_smtp(monkeypatch)

    class FailedSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def starttls(self, **_kwargs):
            raise smtplib.SMTPException("TLS failed")

    monkeypatch.setattr(mail_delivery.smtplib, "SMTP", FailedSMTP)

    with pytest.raises(mail_delivery.EmailDeliveryError, match="SMTP delivery failed"):
        mail_delivery.deliver_email(
            "candidate@example.test", "Interview invitation", "See you soon."
        )


def test_partial_smtp_configuration_is_not_treated_as_simulated(monkeypatch):
    _configure_smtp(monkeypatch)
    monkeypatch.setattr(settings, "smtp_from", "")

    assert mail_delivery.delivery_mode() == "smtp_misconfigured"
    with pytest.raises(mail_delivery.EmailDeliveryError, match="SMTP configuration is incomplete"):
        mail_delivery.deliver_email(
            "candidate@example.test", "Interview invitation", "See you soon."
        )


def test_no_smtp_configuration_is_clearly_simulated(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_from", "")
    monkeypatch.setattr(settings, "smtp_username", "")
    monkeypatch.setattr(settings, "smtp_password", "")

    result = mail_delivery.deliver_email(
        "candidate@example.test", "Interview invitation", "See you soon."
    )

    assert mail_delivery.delivery_mode() == "simulated"
    assert result["delivery_mode"] == "simulated"


def test_smtp_authentication_requires_encrypted_transport(monkeypatch):
    _configure_smtp(monkeypatch)
    monkeypatch.setattr(settings, "smtp_starttls", False)

    assert mail_delivery.delivery_mode() == "smtp_misconfigured"
    with pytest.raises(mail_delivery.EmailDeliveryError, match="requires SMTP_USE_SSL or SMTP_STARTTLS"):
        mail_delivery.deliver_email(
            "candidate@example.test", "Interview invitation", "See you soon."
        )
