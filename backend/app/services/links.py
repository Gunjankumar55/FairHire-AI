"""Extract public profile links (GitHub, LinkedIn, portfolio) from resume text.

Only links that literally appear in the resume are returned - nothing is guessed. The frontend
uses these for a small "visit profile" button, so the reviewer can verify claims at the source.
"""
import re

_URL = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"(?P<host>github\.com|linkedin\.com/in|linkedin\.com/pub)/"
    r"(?P<path>[A-Za-z0-9._%+\-/]+)",
    re.IGNORECASE,
)
_WEB = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_TRAILING = ".,;:!?)]}'\""

# Domains that are almost never a personal portfolio in a resume.
_IGNORED_HOSTS = (
    "example.com", "google.com", "microsoft.com", "w3.org", "schema.org",
    "linkedin.com", "github.com", "twitter.com", "facebook.com", "instagram.com",
)


def _label(kind: str, url: str) -> str:
    tail = url.rstrip("/").split("//")[-1]
    path = tail.split("/", 1)[-1] if "/" in tail else tail
    path = path.split("?")[0].strip("/")
    if kind == "github":
        return f"github.com/{path}" if path else "GitHub"
    if kind == "linkedin":
        return f"linkedin.com/in/{path}" if path else "LinkedIn"
    return tail[:60]


def extract_links(text: str | None) -> list[dict]:
    """Return a de-duplicated, ordered list of public profile links."""
    if not text:
        return []
    found: list[dict] = []
    seen: set[str] = set()

    for match in _URL.finditer(text):
        host = match.group("host").lower()
        url = match.group(0).rstrip(_TRAILING)
        if not url.lower().startswith("http"):
            url = "https://" + url
        kind = "github" if host.startswith("github") else "linkedin"
        key = url.lower().rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        found.append({"type": kind, "url": url, "label": _label(kind, url)})
        if len(found) >= 3:
            return found

    for match in _WEB.finditer(text):
        url = match.group(0).rstrip(_TRAILING)
        key = url.lower().rstrip("/")
        if key in seen:
            continue
        host = url.split("//", 1)[-1].split("/", 1)[0].lower()
        if any(host.endswith(ignored) for ignored in _IGNORED_HOSTS):
            continue
        seen.add(key)
        found.append({"type": "portfolio", "url": url, "label": _label("portfolio", url)})
        if len(found) >= 4:
            break

    return found
