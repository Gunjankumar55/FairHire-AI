"""Protected / prohibited-proxy attribute exclusion (BRD 5.5).

Applied to resume text *before* chunking and embedding, so protected details cannot influence
retrieval, assessment, scoring or explanations. We record only which categories were removed and
how many lines, never the removed values.
"""
import re
from dataclasses import dataclass, field

_PROTECTED = {
    "gender": [r"\bgender\b", r"\bmale\b", r"\bfemale\b", r"\bsex\b", r"\bpronouns?\b"],
    "age": [r"\bage\b", r"\baged\b", r"\byears old\b", r"\bdate of birth\b", r"\bdob\b",
            r"\bborn (on|in)\b"],
    "religion_caste": [r"\breligio\w*\b", r"\bcaste\b", r"\bcommunity\b", r"\bcreed\b"],
    "marital_family": [r"\bmarital\b", r"\bmarried\b", r"\bunmarried\b", r"\bdivorced\b",
                       r"\bpregnan\w*\b", r"\bchildren\b", r"\bspouse\b"],
    "nationality": [r"\bnationality\b", r"\bcitizenship\b", r"\bpassport\b", r"\bvisa status\b"],
    "disability": [r"\bdisabilit\w*\b", r"\bdisabled\b", r"\bmedical condition\b"],
    "photo": [r"\bphotograph\b", r"\bphoto\b", r"\bheadshot\b", r"\bimage attached\b"],
    "race_ethnicity": [r"\brace\b", r"\bracial\b", r"\bethnic\w*\b", r"\bskin colou?r\b"],
    "address_detail": [r"\bhome address\b", r"\bresidential address\b", r"\bpostal address\b"],
}
_COMPILED = {k: [re.compile(p, re.IGNORECASE) for p in v] for k, v in _PROTECTED.items()}


@dataclass
class ExclusionResult:
    pages: list[dict]
    removed: dict[str, int] = field(default_factory=dict)
    lines_removed: int = 0

    @property
    def metadata(self) -> dict:
        return {"removed_categories": self.removed, "lines_removed": self.lines_removed}


def _clean_line(line: str) -> tuple[str, str | None]:
    """Drop any line that references a protected attribute. Keeping the value would leak it and
    keeping the label could still bias the model, so the safest deterministic rule is removal."""
    categories = []
    for category, patterns in _COMPILED.items():
        for pat in patterns:
            if pat.search(line):
                categories.append(category)
                break
    if categories:
        return "", categories[0]
    return line.strip(), None


def exclude_protected_attributes(pages: list[dict]) -> ExclusionResult:
    removed: dict[str, int] = {}
    lines_removed = 0
    out_pages = []
    for page in pages:
        kept = []
        for line in (page.get("text") or "").splitlines():
            if not line.strip():
                continue
            cleaned, category = _clean_line(line)
            if category:
                removed[category] = removed.get(category, 0) + 1
            if not cleaned:
                lines_removed += 1
                continue
            kept.append(cleaned)
        out_pages.append({"page": page.get("page"), "text": "\n".join(kept)})
    return ExclusionResult(pages=out_pages, removed=removed, lines_removed=lines_removed)
