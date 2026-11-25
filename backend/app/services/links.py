"""Extract public profile links (GitHub, LinkedIn, portfolio) from resume text.

Only links that literally appear in the resume are returned - nothing is guessed. The frontend
uses these for a small "visit profile" button, so the reviewer can verify claims at the source.
"""
import re

_URL = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"(?P<host>github\.com|linkedin\.com/in|linkedin\.com/pub|leetcode\.com|leetcode\.cn/u)/"
    r"(?P<path>[A-Za-z0-9._%+\-/]+)",
    re.IGNORECASE,
)
_WEB = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_BARE_WEB = re.compile(
    r"\b(?:www\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}(?:/[^\s<>\"')\]]*)?",
    re.IGNORECASE,
)
_TRAILING = ".,;:!?)]}'\""

# Domains that are almost never a personal portfolio in a resume.
_IGNORED_HOSTS = (
    "example.com", "google.com", "microsoft.com", "w3.org", "schema.org",
    "linkedin.com", "github.com", "leetcode.com", "leetcode.cn",
    "twitter.com", "x.com", "facebook.com", "instagram.com", "youtube.com",
    "gmail.com", "outlook.com", "yahoo.com",
)


def _label(kind: str, url: str) -> str:
    tail = url.rstrip("/").split("//")[-1]
    path = tail.split("/", 1)[-1] if "/" in tail else tail
    path = path.split("?")[0].strip("/")
    if kind == "github":
        return f"github.com/{path}" if path else "GitHub"
    if kind == "linkedin":
        return f"linkedin.com/in/{path}" if path else "LinkedIn"
    if kind == "leetcode":
        handle = path.split("/")[-1] if path else ""
        return f"leetcode.com/{handle}" if handle else "LeetCode"
    return tail[:60]


def _ignored_host(host: str) -> bool:
    """Ignore a known service exactly or as a parent domain, not look-alike domains."""
    host = host.lower().rstrip(".")
    return any(host == ignored or host.endswith("." + ignored) for ignored in _IGNORED_HOSTS)


def extract_links(text: str | None) -> list[dict]:
    """Return a de-duplicated, ordered list of public profile links."""
    if not text:
        return []
    found: list[dict] = []
    seen: set[str] = set()

    def _add(kind: str, url: str) -> bool:
        url = url.rstrip(_TRAILING)
        if not url.lower().startswith("http"):
            url = "https://" + url
        key = url.lower().rstrip("/")
        if key in seen:
            return False
        seen.add(key)
        found.append({"type": kind, "url": url, "label": _label(kind, url)})
        return len(found) >= 5

    for match in _URL.finditer(text):
        host = match.group("host").lower()
        if host.startswith("github"):
            kind = "github"
        elif host.startswith("linkedin"):
            kind = "linkedin"
        elif host.startswith("leetcode"):
            kind = "leetcode"
        else:
            continue
        if _add(kind, match.group(0)):
            return found

    for match in _WEB.finditer(text):
        url = match.group(0).rstrip(_TRAILING)
        host = url.split("//", 1)[-1].split("/", 1)[0].lower()
        if _ignored_host(host):
            continue
        if _add("portfolio", url):
            return found

    # Catch bare domains like "myportfolio.dev/projects" (common in resumes).
    for match in _BARE_WEB.finditer(text):
        raw = match.group(0).rstrip(_TRAILING)
        host = raw.split("/", 1)[0].lower()
        if _ignored_host(host):
            continue
        # A single-letter label like "B.Tech" is commonly an education abbreviation, not a URL.
        if len(host.split(".", 1)[0]) < 2:
            continue
        # A bare domain inside an e-mail address is not a portfolio URL.
        if match.start() > 0 and text[match.start() - 1] == "@":
            continue
        if _add("portfolio", raw):
            return found

    return found
