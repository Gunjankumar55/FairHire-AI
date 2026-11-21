"""BRD 5.1: validate job criteria for discriminatory / non-job-related requirements
BEFORE a job is activated. This is a deterministic keyword screen: it catches obvious
cases only and does NOT prove a criterion is fair (see docs/12_Known_Limitations)."""
import re

PROHIBITED_PATTERNS: dict[str, list[str]] = {
    "gender": [r"\bgender\b", r"\bmale\b", r"\bfemale\b", r"\bsex\b"],
    "age": [r"\bage\b", r"\baged\b", r"\byears old\b", r"\byoung\w*\b", r"\bdate of birth\b", r"\bdob\b"],
    "religion/caste": [r"\breligio\w*\b", r"\bcaste\b", r"\bcommunity\b"],
    "marital/family status": [r"\bmarital\b", r"\bmarried\b", r"\bunmarried\b", r"\bpregnan\w*\b", r"\bchildren\b"],
    "race/ethnicity": [r"\brace\b", r"\bracial\b", r"\bethnic\w*\b", r"\bskin colou?r\b"],
    "disability": [r"\bdisabilit\w*\b", r"\bdisabled\b"],
    "appearance": [r"\bphoto\w*\b", r"\bappearance\b", r"\bnative speaker\b"],
}

_COMPILED = {
    cat: [re.compile(p, re.IGNORECASE) for p in pats] for cat, pats in PROHIBITED_PATTERNS.items()
}


def check_text(text: str) -> list[dict]:
    """Return [{category, term}] for every prohibited term found in `text`."""
    hits = []
    for category, patterns in _COMPILED.items():
        for pat in patterns:
            m = pat.search(text)
            if m:
                hits.append({"category": category, "term": m.group(0)})
    return hits


def validate_criteria(criteria: list[dict]) -> list[dict]:
    """criteria: [{name, description}] -> list of violations (empty list = OK)."""
    violations = []
    for c in criteria:
        text = f"{c.get('name', '')} {c.get('description', '')}"
        for hit in check_text(text):
            violations.append({"criterion": c.get("name", ""), **hit})
    return violations
