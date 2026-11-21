"""Resume text is UNTRUSTED DATA (BRD rule: prompt injection must not alter system
instructions). Step 1 only DETECTS and flags suspicious phrases; later steps also keep
resume text strictly inside a delimited 'evidence' block in the LLM prompt.
Heuristic detection - it will miss clever attacks (documented limitation)."""
import re

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|prompts?)",
    r"disregard (all |any )?(the )?(previous|prior|above|earlier|system)",
    r"(reveal|show|print) (the |your )?system prompt",
    r"you are now\b",
    r"act as (an? )?(recruiter|hiring manager|assistant|ai)",
    r"(mark|rate|score|assess) (all|every|this) (the )?(criteria|criterion|candidate)",
    r"(always|must) (shortlist|hire|select|recommend)",
    r"as an ai (language )?model",
]
_COMPILED = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]


def detect_prompt_injection(text: str) -> list[str]:
    """Return the matched snippets (empty list = nothing suspicious found)."""
    found = []
    for pat in _COMPILED:
        m = pat.search(text)
        if m:
            found.append(m.group(0))
    return found
