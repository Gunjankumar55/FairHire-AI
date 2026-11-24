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


# Non-blocking wording checks (BRD 5.1). They ask the recruiter to make a criterion measurable;
# they do not decide fairness - a human hiring manager still approves the criteria.
_VAGUE = [
    (r"\bexcellent communicat\w*\b", "Clarify 'excellent communication' as a measurable, job-related capability."),
    (r"\bgood communicat\w*\b", "Clarify 'good communication' as a measurable, job-related capability."),
    (r"\bteam player\b", "Replace 'team player' with an observable behaviour relevant to the role."),
    (r"\bhard[- ]working\b", "Describe the observable work requirement instead of an attitude trait."),
    (r"\bculture fit\b", "Avoid 'culture fit'; list concrete job-related behaviours."),
    (r"\bpotential\b", "Specify the capability that can be evidenced rather than vague 'potential'."),
    (r"\battitude\b", "Describe the observable conduct required by the role."),
]
_RELEVANCE = [
    (r"\btop (college|university|institute)\b", "Institution prestige is not a job-related requirement; justify or remove."),
    (r"\btier[ -]?1 (college|institute)\b", "Institution tier is not a job-related requirement; justify or remove."),
    (r"\bpremier (college|institute)\b", "Institution prestige is not a job-related requirement; justify or remove."),
    (r"\bnative speaker\b", "Native-speaker requirements are usually discriminatory; state the actual language level needed."),
]
_VAGUE_C = [(re.compile(p, re.IGNORECASE), m) for p, m in _VAGUE]
_RELEVANCE_C = [(re.compile(p, re.IGNORECASE), m) for p, m in _RELEVANCE]


def review_criteria(criteria: list[dict]) -> dict:
    """Return {violations, warnings}. Violations block creation; warnings are advisory."""
    violations = validate_criteria(criteria)
    warnings: list[dict] = []
    seen: dict[str, str] = {}
    for c in criteria:
        name = (c.get("name") or "").strip()
        text = f"{name} {c.get('description', '')}"
        key = name.lower()
        if key and key in seen:
            warnings.append({"criterion": name, "issue": "duplicate",
                             "message": "This criterion duplicates another criterion."})
        seen[key] = name
        for pat, message in _VAGUE_C:
            if pat.search(text):
                warnings.append({"criterion": name, "issue": "ambiguous", "message": message})
        for pat, message in _RELEVANCE_C:
            if pat.search(text):
                warnings.append({"criterion": name, "issue": "job_relevance", "message": message})
        if len(name) < 3:
            warnings.append({"criterion": name, "issue": "unclear",
                             "message": "Criterion name is too short to assess."})
        weight = c.get("weight", 1.0)
        if weight is None or weight <= 0:
            warnings.append({"criterion": name, "issue": "weight",
                             "message": "Weight must be greater than zero."})
    return {"violations": violations, "warnings": warnings}
