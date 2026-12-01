"""Candidate communication helpers.

FairHire always drafts first. The recruiter reviews and explicitly confirms before a message is
recorded or delivered. Delivery is simulated unless a mail provider is configured, so the demo
works without SMTP. This module builds the draft and the calendar invite.
"""
import json
import os
import re

from app.core.config import settings

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

_DECISION_INTENT = {
    "selected": (
        "congratulate the candidate on being selected and explain that HR will share offer details",
        "Selection update",
    ),
    "interview": (
        "invite the candidate to an interview and ask them to share a few suitable times",
        "Interview invitation",
    ),
    "shortlist": (
        "tell the candidate their application has moved to the next stage and that the team will "
        "share details shortly",
        "Next step for your application",
    ),
    "hold": (
        "explain that the application is on hold while the role is reviewed further, without "
        "promising a timeline",
        "Update on your application",
    ),
    "reject": (
        "respectfully explain that the application will not progress at this stage, thank the "
        "candidate for their time, and do not list reasons",
        "Update on your application",
    ),
}


def extract_email(text: str | None) -> str:
    """Return the first e-mail address in resume text, or an empty string."""
    if not text:
        return ""
    match = _EMAIL.search(text)
    return match.group(0) if match else ""


def _template(job_title: str, decision: str, candidate_name: str, recruiter_name: str,
              note: str) -> dict:
    greeting = f"Hello {candidate_name}," if candidate_name else "Hello,"
    if decision == "selected":
        subject = f"Selection update - {job_title}"
        body = (
            f"{greeting}\n\nCongratulations. We are pleased to let you know that you have been "
            f"selected for the {job_title} role. Our HR team will share the offer details and "
            "next steps with you shortly."
        )
    elif decision == "interview":
        subject = f"Interview invitation - {job_title}"
        body = (
            f"{greeting}\n\nThank you for applying for {job_title}. We would like to invite you to "
            "an interview so we can learn more about your experience.\n\nPlease reply with a few "
            "times that suit you over the next week and we will confirm the details."
        )
    elif decision == "shortlist":
        subject = f"Next step for your application - {job_title}"
        body = (
            f"{greeting}\n\nThank you for applying for {job_title}. Your application has moved to "
            "the next stage of our process and we will contact you shortly with the details."
        )
    elif decision == "hold":
        subject = f"Update on your application - {job_title}"
        body = (
            f"{greeting}\n\nThank you for applying for {job_title}. We are keeping your application "
            "on hold while we review the role further. We will contact you as soon as there is an update."
        )
    elif decision == "reject":
        subject = f"Update on your application - {job_title}"
        body = (
            f"{greeting}\n\nThank you for applying for {job_title} and for the time you invested in "
            "your application. We will not be progressing it further at this stage.\n\nWe appreciate "
            "your interest and wish you well."
        )
    else:
        subject = f"Update on your application - {job_title}"
        body = f"{greeting}\n\nThank you for applying for {job_title}."
    if note.strip():
        body += f"\n\n{note.strip()}"
    body += f"\n\nBest regards,\n{recruiter_name}"
    return {"subject": subject, "body": body, "source": "template", "model": ""}


def _ai_draft(job_title: str, decision: str, candidate_name: str, recruiter_name: str,
              note: str) -> dict | None:
    if settings.llm_provider not in ("google", "gemini"):
        return None
    api_key = settings.gemini_api_key or os.getenv("GOOGLE_API_KEY", "")
    if not api_key:
        return None
    intent = _DECISION_INTENT.get(decision)
    if not intent:
        return None
    goal, subject_hint = intent
    prompt = (
        "You write concise, respectful candidate e-mails for a recruitment team. "
        "Return ONLY JSON: {\"subject\": str, \"body\": str}.\n\n"
        f"Job title: {job_title}\n"
        f"Recruiter name: {recruiter_name}\n"
        f"Candidate name: {candidate_name or 'the candidate'}\n"
        f"Decision: {decision}\n"
        f"Goal: {goal}.\n"
        f"Optional recruiter note to include: {note.strip() or '(none)'}\n\n"
        "Rules: plain text; 2-4 short paragraphs; professional and warm; do not mention AI, models, "
        "scores, weights, evidence coverage, resume parsing, protected attributes, or internal notes. "
        "For a rejection, do not give reasons. Do not promise anything beyond the stated decision. "
        f"Use a subject in the spirit of '{subject_hint} - {job_title}'."
    )
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=settings.llm_timeout_seconds * 1000, api_version="v1beta"
            ),
        )
        response = client.models.generate_content(
            model=settings.llm_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.4, response_mime_type="application/json"
            ),
        )
        data = json.loads((response.text or "").strip())
        subject = str(data.get("subject", "")).strip()
        body = str(data.get("body", "")).strip()
        if not subject or not body:
            return None
        return {"subject": subject[:200], "body": body[:5000], "source": "ai",
                "model": settings.llm_model}
    except Exception:
        # The recruiter still gets a complete, neutral draft; the UI labels it as a template.
        return None


def draft_candidate_email(job_title: str, decision: str, candidate_name: str,
                          recruiter_name: str, note: str = "") -> dict:
    """Return a draft with a `source` of `ai` or `template`."""
    ai = _ai_draft(job_title, decision, candidate_name, recruiter_name, note)
    if ai:
        return ai
    return _template(job_title, decision, candidate_name, recruiter_name, note)


def build_calendar_invite(title: str, start: str, duration_minutes: int = 30,
                          attendee: str = "", description: str = "") -> str:
    """Build a minimal RFC 5545 calendar invite the recruiter can download and attach."""
    from datetime import datetime, timedelta, timezone

    def stamp(value: datetime) -> str:
        return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    start_at = datetime.fromisoformat(start.replace("Z", "+00:00"))
    if start_at.tzinfo is None:
        start_at = start_at.replace(tzinfo=timezone.utc)
    end_at = start_at + timedelta(minutes=duration_minutes)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//FairHire AI//Interview//EN",
        "BEGIN:VEVENT",
        f"UID:{stamp(start_at)}-{abs(hash(title)) % 100000}@fairhire.local",
        f"DTSTAMP:{stamp(datetime.now(timezone.utc))}",
        f"DTSTART:{stamp(start_at)}",
        f"DTEND:{stamp(end_at)}",
        f"SUMMARY:{title}",
    ]
    if attendee:
        lines.append(f"ATTENDEE:mailto:{attendee}")
    if description:
        lines.append(f"DESCRIPTION:{description.replace(chr(10), ' ')}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"
