"""Simulated HR email delivery for the demo; this module never uses a network transport."""

DELIVERY_MODE = "simulated"


def simulate_email(recipient: str, subject: str, body: str) -> dict[str, str]:
    if any(char in recipient + subject for char in "\r\n"):
        raise ValueError("Email recipient and subject must not contain line breaks.")
    if not recipient.strip() or not subject.strip() or not body.strip():
        raise ValueError("Email recipient, subject, and body are required.")
    return {
        "delivery_mode": DELIVERY_MODE,
        "recipient": recipient,
        "subject": subject,
    }
