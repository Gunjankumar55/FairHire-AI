"""Deterministic Responsible-AI validation of the LLM assessment (BRD 5.5, rule 8).

The model is never trusted. Every evidence id must exist in the retrieved set, quoted text must be
present in the cited chunk, and unsafe/unsupported phrasing is rejected before a result is shown.
"""
import re
from dataclasses import dataclass, field

from app.responsible_ai.pii import mask_pii
from app.responsible_ai.protected import _COMPILED as _PROTECTED_PATTERNS

STATUSES = {"Evidenced", "Partially Evidenced", "Not Evidenced"}
LOW_CONFIDENCE = 0.5

_NEGATIVE_CLAIMS = [
    r"\bdoes not know\b", r"\bdoesn't know\b", r"\black(s|ing)?\b",
    r"\bno experience\b", r"\bnot suitable\b", r"\bpoor fit\b", r"\bcultural fit\b",
    r"\bunqualified\b", r"\bweak candidate\b", r"\bcannot do\b",
]
_YEARS_CLAIM = re.compile(r"\b(\d{1,2})\+?\s*years?\b", re.IGNORECASE)
_NEG = [re.compile(p, re.IGNORECASE) for p in _NEGATIVE_CLAIMS]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


@dataclass
class ValidationResult:
    flags: list[dict] = field(default_factory=list)
    fatal: bool = False

    def flag(self, criterion_id, kind: str, message: str, severity: str = "warning"):
        self.flags.append({
            "criterion_id": criterion_id, "type": kind, "message": message, "severity": severity,
        })
        if severity == "error":
            self.fatal = True

    @property
    def summary(self) -> dict:
        errors = sum(1 for f in self.flags if f["severity"] == "error")
        return {"flags": self.flags, "error_count": errors,
                "warning_count": len(self.flags) - errors, "fatal": self.fatal}


def _protected_terms(text: str) -> list[str]:
    found = []
    for category, patterns in _PROTECTED_PATTERNS.items():
        for pat in patterns:
            m = pat.search(text)
            if m:
                found.append(category)
                break
    return found


def validate_assessment(
    assessments: list[dict], criteria: list[dict], evidence_bundle: list[dict]
) -> ValidationResult:
    """assessments: serialized CriterionAssessment dicts. Returns flags; fatal blocks acceptance."""
    result = ValidationResult()
    criteria_by_id = {c["id"]: c for c in criteria}
    allowed = {b["criterion_id"]: {h["chunk_uid"]: h for h in b.get("evidence", [])}
               for b in evidence_bundle}

    seen: set[int] = set()
    for a in assessments:
        cid = a.get("criterion_id")
        if cid in seen:
            result.flag(cid, "duplicate_assessment", "Criterion was assessed more than once.", "error")
            continue
        seen.add(cid)
        if cid not in criteria_by_id:
            result.flag(cid, "unknown_criterion", "Assessment refers to a criterion that was not retrieved.", "error")
            continue

        status = a.get("status")
        if status not in STATUSES:
            result.flag(cid, "invalid_status", f"Status '{status}' is not allowed.", "error")
        confidence = a.get("confidence")
        if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            result.flag(cid, "invalid_confidence", "Confidence must be between 0 and 1.", "error")

        ids = a.get("evidence_chunk_ids") or []
        cited = []
        for chunk_id in ids:
            if chunk_id not in allowed.get(cid, {}):
                result.flag(cid, "invalid_evidence_id",
                            f"Chunk '{chunk_id}' was not retrieved for this criterion.", "error")
            else:
                cited.append(allowed[cid][chunk_id])

        support = a.get("supporting_text") or ""
        if status == "Not Evidenced":
            result.flag(cid, "missing_evidence",
                        "No supporting evidence found; recorded as Not Evidenced, not as a negative claim.",
                        "info")
            if ids:
                result.flag(cid, "status_evidence_conflict",
                            "Status is Not Evidenced but evidence ids were cited.", "error")
        else:
            if not ids:
                result.flag(cid, "missing_citation",
                            "A supported status must cite at least one retrieved chunk.", "error")
            if not support.strip():
                result.flag(cid, "missing_supporting_text",
                            "A supported status must include quoted supporting text.", "error")
            elif cited:
                normalized = _norm(support)
                matched_chunk = any(
                    normalized in _norm(mask_pii(h["text"]).text) or normalized in _norm(h["text"])
                    for h in cited
                )
                if not matched_chunk:
                    result.flag(cid, "supporting_text_mismatch",
                                "Supporting text does not appear in the cited chunk.", "error")

        text_to_check = f"{support} {a.get('explanation', '')}"
        for pat in _NEG:
            if pat.search(text_to_check):
                result.flag(cid, "unsupported_negative_claim",
                            "Explanation makes a negative factual claim not supported by evidence.", "error")
                break
        protected = _protected_terms(text_to_check)
        if protected:
            result.flag(cid, "protected_attribute_reference",
                        f"Explanation references a protected category ({', '.join(protected)}).", "error")

        for m in _YEARS_CLAIM.finditer(text_to_check):
            years = m.group(1)
            evidence_text = " ".join(h["text"] for h in cited)
            if years not in evidence_text:
                result.flag(cid, "unsupported_experience_claim",
                            f"Explanation claims {years} years of experience not present in the evidence.",
                            "error")
                break

        if isinstance(confidence, (int, float)) and confidence < LOW_CONFIDENCE and status != "Not Evidenced":
            result.flag(cid, "low_confidence",
                        f"Confidence {confidence:.2f} is below the review threshold {LOW_CONFIDENCE}.",
                        "warning")
        if status == "Partially Evidenced":
            result.flag(cid, "partial_evidence",
                        "Only partial evidence was found; reviewer attention recommended.", "warning")

    for cid in criteria_by_id:
        if cid not in seen:
            result.flag(cid, "missing_assessment", "No assessment was returned for this criterion.", "error")
    return result
