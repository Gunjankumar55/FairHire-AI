"""Optional e-mail delivery for HR messages.

Brevo's transactional e-mail API is used when BREVO_API_KEY and BREVO_SENDER_EMAIL are set.
Plain SMTP remains available as a fallback. When neither is configured, messages are simulated
and clearly labelled as such; a message is never silently claimed as sent.
"""
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from app.core.config import settings

EMAIL_MODES = ("smtp", "brevo")


class EmailDeliveryError(RuntimeError):
    """Raised when an enabled mail transport cannot deliver a message."""


def delivery_mode() -> str:
    if settings.brevo_api_key or settings.brevo_sender_email:
        return "brevo" if _brevo_configuration_error() is None else "brevo_misconfigured"
    configured = any(
        (settings.smtp_host, settings.smtp_from, settings.smtp_username, settings.smtp_password)
    )
    if not configured:
        return "simulated"
    return "smtp" if _smtp_configuration_error() is None else "smtp_misconfigured"


def _brevo_configuration_error() -> str | None:
    if not settings.brevo_api_key:
        return "Set BREVO_API_KEY."
    if not settings.brevo_sender_email:
        return "Set BREVO_SENDER_EMAIL to an address verified in Brevo."
    return None


def _smtp_configuration_error() -> str | None:
    if not settings.smtp_host or not settings.smtp_from:
        return "Set both SMTP_HOST and SMTP_FROM."
    if settings.smtp_username and not settings.smtp_password:
        return "SMTP_PASSWORD is required when SMTP_USERNAME is set."
    if settings.smtp_password and not settings.smtp_username:
        return "SMTP_USERNAME is required when SMTP_PASSWORD is set."
    if settings.smtp_use_ssl and settings.smtp_starttls:
        return "Choose SMTP_USE_SSL or SMTP_STARTTLS, not both."
    if settings.smtp_username and not (settings.smtp_use_ssl or settings.smtp_starttls):
        return "SMTP authentication requires SMTP_USE_SSL or SMTP_STARTTLS."
    return None


def _validate_message(recipient: str, subject: str, body: str) -> None:
    for value in (recipient, subject, settings.smtp_from, settings.brevo_sender_email):
        if any(char in value for char in "\r\n"):
            raise ValueError("Email addresses and subject must not contain line breaks.")
    if not recipient.strip() or not subject.strip() or not body.strip():
        raise ValueError("Email recipient, subject, and body are required.")


def simulate_email(recipient: str, subject: str, body: str) -> dict[str, str]:
    _validate_message(recipient, subject, body)
    return {
        "delivery_mode": "simulated",
        "recipient": recipient,
        "subject": subject,
    }


def deliver_email(recipient: str, subject: str, body: str) -> dict[str, str]:
    _validate_message(recipient, subject, body)
    mode = delivery_mode()
    if mode == "simulated":
        return simulate_email(recipient, subject, body)
    if mode.startswith("brevo"):
        return _deliver_brevo(recipient, subject, body)

    configuration_error = _smtp_configuration_error()
    if configuration_error:
        raise EmailDeliveryError(f"SMTP configuration is incomplete: {configuration_error}")

    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    try:
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
                context=ssl.create_default_context(),
            ) as server:
                _send(server, message)
        else:
            with smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            ) as server:
                if settings.smtp_starttls:
                    server.starttls(context=ssl.create_default_context())
                _send(server, message)
    except (OSError, ssl.SSLError, smtplib.SMTPException) as exc:
        raise EmailDeliveryError(
            f"SMTP delivery failed ({type(exc).__name__}). Check the mail server settings."
        ) from exc

    return {"delivery_mode": "smtp", "recipient": recipient, "subject": subject}


def _deliver_brevo(recipient: str, subject: str, body: str) -> dict[str, str]:
    """Send through Brevo's transactional e-mail API (https://developers.brevo.com/)."""
    configuration_error = _brevo_configuration_error()
    if configuration_error:
        raise EmailDeliveryError(f"Brevo configuration is incomplete: {configuration_error}")

    payload = {
        "sender": {
            "email": settings.brevo_sender_email,
            "name": settings.brevo_sender_name or settings.company_name,
        },
        "to": [{"email": recipient}],
        "subject": subject,
        "textContent": body,
    }
    try:
        response = httpx.post(
            settings.brevo_api_url,
            headers={
                "api-key": settings.brevo_api_key,
                "accept": "application/json",
                "content-type": "application/json",
            },
            json=payload,
            timeout=settings.smtp_timeout_seconds,
        )
    except httpx.HTTPError as exc:
        raise EmailDeliveryError(
            f"Brevo delivery failed ({type(exc).__name__}). Check the network connection."
        ) from exc

    if response.status_code >= 400:
        detail = ""
        try:
            detail = response.json().get("message", "")
        except ValueError:
            detail = response.text[:200]
        suffix = f" {detail}" if detail else ""
        raise EmailDeliveryError(
            f"Brevo rejected the message (HTTP {response.status_code}).{suffix}"
        )
    return {"delivery_mode": "brevo", "recipient": recipient, "subject": subject}


def _send(server, message: EmailMessage) -> None:
    if settings.smtp_username:
        server.login(settings.smtp_username, settings.smtp_password)
    refused = server.send_message(message)
    if refused:
        raise EmailDeliveryError("The SMTP server refused the recipient address.")
