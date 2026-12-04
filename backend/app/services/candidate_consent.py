"""Shared candidate consent wording and versioning for every candidate-facing entry point."""
import hashlib

CONSENT_PURPOSE = "recruitment_screening"
CONSENT_POLICY_VERSION = "candidate-consent-v1"
CONSENT_TEXT = (
    "I consent to FairHire AI and the recruiting team processing my resume and application "
    "details for this job. I understand that automated evidence extraction may be used to support "
    "a human recruiter's review, that a human reviewer records the final decision, and that my "
    "data will not be used for unrelated purposes. I can ask for a correction or review and can "
    "withdraw this consent at any time."
)
CONSENT_TEXT_HASH = hashlib.sha256(CONSENT_TEXT.encode("utf-8")).hexdigest()
