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
