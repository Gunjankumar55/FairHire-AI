"""Render an approved offer letter as a printable PDF attachment.

PyMuPDF is already a dependency for resume parsing, so this module adds no package. The layout
is deliberately simple and deterministic: the same approved draft always produces the same
document, which keeps the outbox copy auditable.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

import pymupdf

MARGIN_X = 56
TOP = 56
BOTTOM = 64
LINE_HEIGHT = 16
BODY_SIZE = 11
FONT = "helv"
BOLD = "hebo"
INK = (0.08, 0.13, 0.23)
MUTED = (0.34, 0.39, 0.48)
ACCENT = (0.13, 0.83, 0.93)


def _clean(text: str | None) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").encode(
        "latin-1", "replace"
    ).decode("latin-1")


def _width(text: str, size: float, font: str = FONT) -> float:
    return pymupdf.get_text_length(text, fontname=font, fontsize=size)


def _wrap(text: str, max_width: float, size: float, font: str = FONT) -> list[str]:
    """Wrap text to the given width, preserving blank lines between paragraphs."""
    lines: list[str] = []
    for raw in text.split("\n"):
        if not raw.strip():
            lines.append("")
            continue
        current = ""
        for word in raw.split():
            candidate = word if not current else f"{current} {word}"
            if _width(candidate, size, font) <= max_width:
                current = candidate
                continue
            if current:
                lines.append(current)
            # Hard-split a single word that is still too wide.
            while _width(word, size, font) > max_width and len(word) > 1:
                cut = len(word)
                while cut > 1 and _width(word[:cut], size, font) > max_width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            current = word
        if current:
            lines.append(current)
    return lines


def _draw_header(page, width: float, *, first: bool, subject: str, meta: list[str]) -> float:
    page.insert_text((MARGIN_X, TOP + 14), "FairHire AI", fontname=BOLD, fontsize=20, color=INK)
    page.insert_text(
        (MARGIN_X, TOP + 30),
        "TALENT ACQUISITION & RECRUITMENT",
        fontname=FONT,
        fontsize=7.5,
        color=MUTED,
    )
    page.draw_line(
        (MARGIN_X, TOP + 40), (width - MARGIN_X, TOP + 40), color=ACCENT, width=1.6
    )
    y = TOP + 64
    if first:
        for line in _wrap(_clean(subject), width - 2 * MARGIN_X, 15, BOLD):
            page.insert_text((MARGIN_X, y), line, fontname=BOLD, fontsize=15, color=INK)
            y += 20
        y += 4
        for line in meta:
            page.insert_text((MARGIN_X, y), line, fontname=FONT, fontsize=9, color=MUTED)
            y += 14
        if meta:
            y += 6
            page.draw_line((MARGIN_X, y), (width - MARGIN_X, y), color=(0.85, 0.88, 0.93))
            y += 18
    return max(y, TOP + 90)


def _draw_footer(page, width: float, height: float, *, generated: str) -> None:
    page.draw_line(
        (MARGIN_X, height - BOTTOM + 20), (width - MARGIN_X, height - BOTTOM + 20),
        color=(0.85, 0.88, 0.93),
    )
    page.insert_text(
        (MARGIN_X, height - BOTTOM + 36),
        f"FairHire AI · Generated {generated}",
        fontname=FONT,
        fontsize=7.5,
        color=MUTED,
    )
    page.insert_text(
        (width - MARGIN_X - 24, height - BOTTOM + 36),
        f"Page {page.number + 1}",
        fontname=FONT,
        fontsize=7.5,
        color=MUTED,
    )


def render_offer_letter_pdf(
    *,
    subject: str,
    body: str,
    candidate_name: str = "",
    job_title: str = "",
    reference: str = "",
    generated_at: datetime | None = None,
) -> bytes:
    """Build the offer PDF and return its bytes."""
    when = generated_at or datetime.now(timezone.utc)
    generated = when.strftime("%d %B %Y")
    meta = [line for line in (
        f"Candidate: {candidate_name}" if candidate_name else "",
        f"Role: {job_title}" if job_title else "",
        f"Reference: {reference}" if reference else "",
        f"Generated: {generated}",
    ) if line]

    rect = pymupdf.paper_rect("a4")
    width, height = rect.width, rect.height
    lines = _wrap(_clean(body), width - 2 * MARGIN_X, BODY_SIZE)

    doc = pymupdf.open()
    remaining = lines
    first = True
    while True:
        page = doc.new_page(width=width, height=height)
        y = _draw_header(page, width, first=first, subject=subject, meta=meta)
        capacity = max(1, int((height - BOTTOM - y) // LINE_HEIGHT))
        chunk, remaining = remaining[:capacity], remaining[capacity:]
        for line in chunk:
            if line:
                page.insert_text((MARGIN_X, y), line, fontname=FONT, fontsize=BODY_SIZE, color=INK)
            y += LINE_HEIGHT
        _draw_footer(page, width, height, generated=generated)
        first = False
        if not remaining:
            break

    data = doc.tobytes()
    doc.close()
    return data


def offer_letter_filename(
    candidate_name: str = "", job_title: str = "", when: date | None = None
) -> str:
    """Build a safe, human-readable attachment filename."""
    parts = [
        re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-")
        for value in ("Offer", candidate_name, job_title)
        if value and value.strip()
    ]
    stem = "-".join(part for part in parts if part) or "FairHire-Offer"
    stamp = (when or date.today()).isoformat()
    return f"{stem[:120]}-{stamp}.pdf"
