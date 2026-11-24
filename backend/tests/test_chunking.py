from app.services.chunking import chunk_pages

PAGES = [{"page": 1, "text": "Aarav Test\nSkills\nPython, SQL\nProjects\nBuilt a REST API.\nDeployed on AWS."},
         {"page": 2, "text": "Education\nB.Tech Computer Science"}]


def test_sections_become_separate_chunks_and_header_dropped():
    chunks = chunk_pages(PAGES)
    assert [c.section for c in chunks] == ["skills", "projects", "education"]
    assert all("Aarav" not in c.text for c in chunks)


def test_page_numbers_preserved():
    chunks = chunk_pages(PAGES)
    assert chunks[0].page == 1 and chunks[2].page == 2


def test_long_section_is_split_by_max_chars():
    long = {"page": 1, "text": "Projects\n" + "\n".join(f"Line number {i} about building a service" for i in range(20))}
    chunks = chunk_pages([long], max_chars=120)
    assert len(chunks) > 3
    assert all(len(c.text) <= 120 for c in chunks)


def test_header_kept_when_resume_has_no_headings():
    chunks = chunk_pages([{"page": 1, "text": "Some plain text resume\nwith no headings at all"}])
    assert len(chunks) == 1 and chunks[0].section == "header"


def test_embedding_text_has_section_label():
    assert chunk_pages(PAGES)[0].embedding_text.startswith("skills: ")


def test_empty_pages_give_no_chunks():
    assert chunk_pages([{"page": 1, "text": ""}]) == []
