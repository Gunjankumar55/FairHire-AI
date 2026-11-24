"""Presidio-based PII masking with a documented regex fallback.

Only the entity *category* and the number masked are ever returned; the sensitive values never
leave this function. The original resume stays in the controlled database record.
"""
import re
from dataclasses import dataclass, field
from functools import lru_cache

from app.core.config import settings

# Categories relevant to a resume. Deliberately excludes e.g. ORG so employer names survive.
ENTITIES = [
    "PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "LOCATION", "DATE_TIME",
    "IP_ADDRESS", "URL", "CREDIT_CARD", "IBAN_CODE", "US_SSN", "MEDICAL_LICENSE",
]

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\d[\s-]?){9,12}\d(?!\d)")


@dataclass
class MaskResult:
    text: str
    entity_counts: dict[str, int] = field(default_factory=dict)
    engine: str = "presidio:en_core_web_sm"
    status: str = "ok"

    @property
    def metadata(self) -> dict:
        return {
            "status": self.status,
            "engine": self.engine,
            "entity_counts": self.entity_counts,
            "entities_masked": sum(self.entity_counts.values()),
        }


@lru_cache(maxsize=1)
def _analyzers():
    from presidio_analyzer import AnalyzerEngine
    from presidio_anonymizer import AnonymizerEngine

    return AnalyzerEngine(), AnonymizerEngine()


def _regex_spans(text: str) -> list[dict]:
    spans = []
    for pattern, category in ((_EMAIL_RE, "EMAIL_ADDRESS"), (_PHONE_RE, "PHONE_NUMBER")):
        for m in pattern.finditer(text):
            spans.append({"start": m.start(), "end": m.end(), "entity_type": category})
    return spans


def mask_pii(text: str) -> MaskResult:
    """Replace detected identifiers with <ENTITY_TYPE> placeholders."""
    if not text:
        return MaskResult(text="")

    spans: list[dict] = []
    status, engine = "ok", "presidio:en_core_web_sm"
    if settings.pii_engine != "regex":
        try:
            analyzer, _ = _analyzers()
            for r in analyzer.analyze(text=text, entities=ENTITIES, language="en"):
                spans.append({"start": r.start, "end": r.end, "entity_type": r.entity_type})
        except Exception:
            # Documented fallback: regex covers e-mail/phone only (see docs/12_Known_Limitations).
            status, engine = "fallback_regex", "regex-fallback"
    else:
        # Test/offline mode. Not equivalent to Presidio - documented as a reduced-coverage mode.
        status, engine = "fallback_regex", "regex-reduced"
    spans.extend(_regex_spans(text))

    # Remove overlaps, keeping the longest span, then replace from the end.
    spans.sort(key=lambda s: (s["start"], -(s["end"] - s["start"])))
    chosen, last_end = [], -1
    for s in spans:
        if s["start"] >= last_end:
            chosen.append(s)
            last_end = s["end"]

    counts: dict[str, int] = {}
    masked = text
    for s in sorted(chosen, key=lambda s: s["start"], reverse=True):
        masked = masked[: s["start"]] + f"<{s['entity_type']}>" + masked[s["end"]:]
        counts[s["entity_type"]] = counts.get(s["entity_type"], 0) + 1
    return MaskResult(text=masked, entity_counts=counts, engine=engine, status=status)
