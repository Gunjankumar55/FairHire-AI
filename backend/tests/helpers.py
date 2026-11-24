import re
import zlib

import pymupdf

SAMPLE_RESUME = """Aarav Test
Skills
Python, FastAPI, SQL, MySQL, Git
Projects
Built a student management REST API using Python and FastAPI with a MySQL database.
Deployed the application on AWS EC2.
Education
B.Tech in Computer Science, 2026"""


def make_pdf(pages: list[str]) -> bytes:
    """Build a synthetic PDF in memory. Empty string => blank page (no text)."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((50, 60), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def fake_embed(text: str, dim: int = 256) -> list[float]:
    """Deterministic bag-of-words 'embedding' so retrieval tests need no model download.
    It matches shared WORDS only; the real semantic model is covered by the integration test."""
    vec = [0.0] * dim
    for tok in re.findall(r"[a-z0-9+#]+", text.lower()):
        vec[zlib.crc32(tok.encode()) % dim] += 1.0
    norm = sum(v * v for v in vec) ** 0.5 or 1.0
    return [v / norm for v in vec]
