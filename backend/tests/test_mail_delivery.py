import smtplib

import pytest

from app.core.config import settings
from app.services import mail_delivery


def _clear_brevo(monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "")
    monkeypatch.setattr(settings, "brevo_sender_email", "")


def _configure_smtp(monkeypatch):
    _clear_brevo(monkeypatch)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_username", "hr-user")
    monkeypatch.setattr(settings, "smtp_password", "test-password")
    monkeypatch.setattr(settings, "smtp_from", "hr@example.test")
    monkeypatch.setattr(settings, "smtp_use_ssl", False)
    monkeypatch.setattr(settings, "smtp_starttls", True)
    monkeypatch.setattr(settings, "smtp_timeout_seconds", 5)


class _FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = ""

    def json(self):
        return self._payload


def test_brevo_delivery_takes_precedence_over_smtp(monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    monkeypatch.setattr(settings, "brevo_sender_email", "hr@verified.example")
    monkeypatch.setattr(settings, "brevo_sender_name", "FairHire Hiring")
    captured = {}

    def fake_post(url, headers, json, timeout):
        captured.update(url=url, headers=headers, json=json, timeout=timeout)
        return _FakeResponse(201, {"messageId": "<abc@brevo>"})

    monkeypatch.setattr(mail_delivery.httpx, "post", fake_post)

    result = mail_delivery.deliver_email(
        "candidate@example.test", "Interview invitation", "See you soon."
    )

    assert result["delivery_mode"] == "brevo"
    assert mail_delivery.delivery_mode() == "brevo"
    assert captured["url"] == settings.brevo_api_url
    assert captured["headers"]["api-key"] == "xkeysib-test"
    assert captured["json"]["sender"] == {
        "email": "hr@verified.example", "name": "FairHire Hiring"
    }
    assert captured["json"]["to"] == [{"email": "candidate@example.test"}]
    assert captured["json"]["subject"] == "Interview invitation"
    assert captured["json"]["textContent"] == "See you soon."


def test_brevo_rejection_is_not_reported_as_sent(monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    monkeypatch.setattr(settings, "brevo_sender_email", "hr@verified.example")
    monkeypatch.setattr(
        mail_delivery.httpx, "post",
        lambda *args, **kwargs: _FakeResponse(401, {"message": "Key not authorised"}),
    )

    with pytest.raises(mail_delivery.EmailDeliveryError, match="Brevo rejected the message"):
        mail_delivery.deliver_email(
            "candidate@example.test", "Interview invitation", "See you soon."
        )


def test_partial_brevo_configuration_blocks_send(monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    monkeypatch.setattr(settings, "brevo_sender_email", "")

    assert mail_delivery.delivery_mode() == "brevo_misconfigured"
    with pytest.raises(mail_delivery.EmailDeliveryError, match="Brevo configuration is incomplete"):
        mail_delivery.deliver_email(
            "candidate@example.test", "Interview invitation", "See you soon."
        )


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
    assert captured["message"].get_content().strip() == "See you soon."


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


def test_partial_smtp_configuration_does_not_fall_back_to_simulation(monkeypatch):
    _configure_smtp(monkeypatch)
    monkeypatch.setattr(settings, "smtp_from", "")

    assert mail_delivery.delivery_mode() == "smtp_misconfigured"
    with pytest.raises(mail_delivery.EmailDeliveryError, match="SMTP configuration is incomplete"):
        mail_delivery.deliver_email(
            "candidate@example.test", "Interview invitation", "See you soon."
        )


def test_smtp_authentication_requires_encrypted_transport(monkeypatch):
    _configure_smtp(monkeypatch)
    monkeypatch.setattr(settings, "smtp_starttls", False)

    assert mail_delivery.delivery_mode() == "smtp_misconfigured"
    with pytest.raises(mail_delivery.EmailDeliveryError, match="requires SMTP_USE_SSL or SMTP_STARTTLS"):
        mail_delivery.deliver_email(
            "candidate@example.test", "Interview invitation", "See you soon."
        )
