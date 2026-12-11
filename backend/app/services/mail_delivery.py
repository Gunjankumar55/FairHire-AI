"""Optional SMTP delivery for HR messages.

When SMTP is not configured, messages are simulated and clearly labelled as such; a message is
never silently claimed as sent.
"""
import smtplib
import ssl
from email.message import EmailMessage
from html import escape
from pathlib import Path

from app.core.config import settings


class EmailDeliveryError(RuntimeError):
    """Raised when an enabled mail transport cannot deliver a message."""


def delivery_mode() -> str:
    configured = any(
        (settings.smtp_host, settings.smtp_from, settings.smtp_username, settings.smtp_password)
    )
    if configured:
        return "smtp" if _smtp_configuration_error() is None else "smtp_misconfigured"
    return "simulated"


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
    for value in (recipient, subject, settings.smtp_from):
        if any(char in value for char in "\r\n"):
            raise ValueError("Email addresses and subject must not contain line breaks.")
    if not recipient.strip() or not subject.strip() or not body.strip():
        raise ValueError("Email recipient, subject, and body are required.")


Attachment = tuple[str, bytes, str]


def _attachment_names(attachments: list[Attachment] | None) -> list[str]:
    names = []
    for filename, data, _subtype in attachments or []:
        if not filename.strip() or any(char in filename for char in "\r\n"):
            raise ValueError("Attachment filenames must be non-empty and free of line breaks.")
        if not data:
            raise ValueError("Attachment content is empty.")
        names.append(filename)
    return names


def simulate_email(
    recipient: str, subject: str, body: str, attachments: list[Attachment] | None = None
) -> dict:
    _validate_message(recipient, subject, body)
    return {
        "delivery_mode": "simulated",
        "recipient": recipient,
        "subject": subject,
        "attachments": _attachment_names(attachments),
    }


def deliver_email(
    recipient: str, subject: str, body: str, attachments: list[Attachment] | None = None
) -> dict:
    _validate_message(recipient, subject, body)
    attachment_names = _attachment_names(attachments)
    mode = delivery_mode()
    if mode == "simulated":
        if attachments:
            return simulate_email(recipient, subject, body, attachments)
        return simulate_email(recipient, subject, body)

    configuration_error = _smtp_configuration_error()
    if configuration_error:
        raise EmailDeliveryError(f"SMTP configuration is incomplete: {configuration_error}")

    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    message.add_alternative(_html_email_body(body), subtype="html")
    html_part = message.get_body(preferencelist=("html",))
    if html_part is None:
        raise EmailDeliveryError("The HTML e-mail body could not be prepared.")
    html_part.add_related(
        _email_banner(),
        maintype="image",
        subtype="png",
        cid="<fairhire-logo>",
        disposition="inline",
        filename="FairHire-AI-Logo.png",
    )
    for filename, data, subtype in attachments or []:
        message.add_attachment(
            data,
            maintype="application",
            subtype=subtype or "octet-stream",
            filename=filename,
        )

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

    return {
        "delivery_mode": "smtp",
        "recipient": recipient,
        "subject": subject,
        "attachments": attachment_names,
    }


def _html_email_body(body: str) -> str:
    safe_body = escape(body).replace("\n", "<br>\n")
    return (
        '<!doctype html><html><body style="margin:0;background:#f2f4f8;'
        'font-family:Arial,Helvetica,sans-serif;color:#14213d">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="background:#f2f4f8;padding:24px 12px"><tr><td align="center">'
        '<table role="presentation" width="640" cellspacing="0" cellpadding="0" '
        'style="width:100%;max-width:640px;background:#ffffff;border-radius:12px;'
        'overflow:hidden">'
        '<tr><td bgcolor="#e9ecff" style="background:#e9ecff;border-bottom:4px solid #22d3ee;'
        'padding:18px 24px">'
        '<img src="cid:fairhire-logo" alt="FairHire AI" width="360" '
        'style="display:block;width:100%;max-width:360px;height:auto;border:0">'
        '<div style="margin-top:5px;font-size:10px;line-height:1.4;letter-spacing:1.4px;'
        'text-transform:uppercase;color:#526079">Talent Acquisition &amp; Recruitment</div>'
        '</td></tr>'
        '<tr><td style="padding:30px 32px;font-size:15px;line-height:1.7">'
        f"{safe_body}"
        '</td></tr><tr><td style="padding:16px 32px;background:#f7f8fb;'
        'color:#526079;font-size:12px;border-top:1px solid #e5e9f2">'
        'FairHire AI - Talent Acquisition &amp; Recruitment'
        '</td></tr></table></td></tr></table></body></html>'
    )


def _email_banner() -> bytes:
    path = Path(__file__).resolve().parents[3] / "frontend" / "public" / "fairhire-email-logo.png"
    try:
        return path.read_bytes()
    except OSError as exc:
        raise EmailDeliveryError("The FairHire email logo image is unavailable.") from exc


def _send(server, message: EmailMessage) -> None:
    if settings.smtp_username:
        server.login(settings.smtp_username, settings.smtp_password)
    refused = server.send_message(message)
    if refused:
        raise EmailDeliveryError("The SMTP server refused the recipient address.")
