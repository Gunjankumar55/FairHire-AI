"""Split resume pages into small, section-aware chunks that remember where they came from.

Strategy (see docs/04_RAG_Pipeline.md):
 - walk the resume line by line, tracking the current section (skills, projects, ...)
 - never mix text from two sections in one chunk
 - inside a section, pack consecutive lines until MAX_CHARS, then start a new chunk
 - the 'header' block (name / contact details) is NOT indexed when real sections exist:
   contact details are irrelevant to job criteria (data minimisation)
"""
from dataclasses import dataclass

from app.services.pdf_parser import canonical_heading

MAX_CHARS = 450


@dataclass
class Chunk:
    index: int
    section: str
    page: int          # page on which the chunk starts
    pages: list[int]   # every page the chunk touches
    text: str

    @property
    def embedding_text(self) -> str:
        """Text that is embedded: section label + content (helps short skill lists match)."""
        return f"{self.section}: {self.text}"


def chunk_pages(pages: list[dict], max_chars: int = MAX_CHARS) -> list[Chunk]:
    # 1) flatten to (page, section, line)
    lines: list[tuple[int, str, str]] = []
    section = "header"
    for p in pages:
        for raw in p["text"].splitlines():
            line = raw.strip()
            if not line:
                continue
            heading = canonical_heading(line)
            if heading:
                section = heading
                continue
            lines.append((p["page"], section, line))

    # 2) pack lines into chunks, section by section
    raw_chunks: list[dict] = []
    cur: dict | None = None
    for page, sec, line in lines:
        too_long = cur is not None and len(cur["text"]) + 1 + len(line) > max_chars
        if cur is None or cur["section"] != sec or too_long:
            if cur:
                raw_chunks.append(cur)
            cur = {"section": sec, "page": page, "pages": {page}, "text": line}
        else:
            cur["text"] += "\n" + line
            cur["pages"].add(page)
    if cur:
        raw_chunks.append(cur)

    # 3) data minimisation: drop header chunks if there is anything else to index
    if any(c["section"] != "header" for c in raw_chunks):
        raw_chunks = [c for c in raw_chunks if c["section"] != "header"]

    return [
        Chunk(index=i, section=c["section"], page=c["page"], pages=sorted(c["pages"]), text=c["text"])
        for i, c in enumerate(raw_chunks)
    ]
