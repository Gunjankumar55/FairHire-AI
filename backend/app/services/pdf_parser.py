"""PDF -> text + pages + sections using PyMuPDF.
Output keeps page numbers and section names so later steps can cite exact evidence."""
import re
from dataclasses import dataclass

import pymupdf

from app.core.config import settings


class ResumeParseError(Exception):
    """Controlled failure (BRD: unreadable documents -> controlled error, never a crash)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# heading text (lowercase) -> canonical section name
HEADINGS = {
    "summary": "summary", "profile": "summary", "objective": "summary", "career objective": "summary",
    "skills": "skills", "technical skills": "skills", "key skills": "skills", "core skills": "skills",
    "experience": "experience", "work experience": "experience", "professional experience": "experience",
    "internship": "experience", "internships": "experience",
    "projects": "projects", "academic projects": "projects", "personal projects": "projects",
    "education": "education", "academics": "education",
    "certifications": "certifications", "certificates": "certifications",
    "achievements": "achievements", "awards": "achievements",
}


@dataclass
class ParsedResume:
    page_count: int
    pages: list[dict]      # [{"page": 1, "text": "..."}]
    full_text: str
    sections: list[dict]   # [{"name": "skills", "pages": [1], "text": "..."}]


def _canonical_heading(line: str) -> str | None:
    cleaned = re.sub(r"[:\-–—_]+$", "", line.strip()).strip().lower()
    return HEADINGS.get(cleaned)


def split_sections(pages: list[dict]) -> list[dict]:
    """Walk the text line by line; a known heading starts a new section."""
    sections: list[dict] = []
    cur = {"name": "header", "pages": set(), "lines": []}
    for p in pages:
        for line in p["text"].splitlines():
            if not line.strip():
                continue
            heading = _canonical_heading(line)
            if heading:
                if cur["lines"]:
                    sections.append(cur)
                cur = {"name": heading, "pages": {p["page"]}, "lines": []}
                continue
            cur["pages"].add(p["page"])
            cur["lines"].append(line.strip())
    if cur["lines"]:
        sections.append(cur)
    return [
        {"name": s["name"], "pages": sorted(s["pages"]), "text": "\n".join(s["lines"])}
        for s in sections
    ]


def parse_pdf(data: bytes, max_pages: int | None = None, min_text_chars: int | None = None) -> ParsedResume:
    max_pages = max_pages or settings.max_pages
    min_text_chars = min_text_chars or settings.min_text_chars

    if not data.startswith(b"%PDF-"):
        raise ResumeParseError("not_pdf", "File content is not a valid PDF.")

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise ResumeParseError("unreadable", "The PDF could not be opened (corrupt or malformed).")

    try:
        if doc.needs_pass:
            raise ResumeParseError("encrypted", "Password-protected PDFs are not supported.")
        if doc.page_count == 0:
            raise ResumeParseError("unreadable", "The PDF has no pages.")
        if doc.page_count > max_pages:
            raise ResumeParseError(
                "too_many_pages", f"Resume has {doc.page_count} pages; the maximum is {max_pages}."
            )
        pages = [
            {"page": i + 1, "text": page.get_text("text").strip()} for i, page in enumerate(doc)
        ]
        page_count = doc.page_count
    except ResumeParseError:
        raise
    except Exception:
        raise ResumeParseError("unreadable", "Text extraction failed for this PDF.")
    finally:
        doc.close()

    full_text = "\n\n".join(p["text"] for p in pages if p["text"])
    if len(re.sub(r"\s+", "", full_text)) < min_text_chars:
        raise ResumeParseError(
            "no_text",
            "Almost no text could be extracted. The PDF may be scanned or empty "
            "(OCR is outside the MVP scope).",
        )
    return ParsedResume(
        page_count=page_count, pages=pages, full_text=full_text, sections=split_sections(pages)
    )
