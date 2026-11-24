"""Uses the REAL embedding model (downloads it on first run). Run with:  pytest -m integration -v -s"""
import pytest

from app.core.config import settings
from app.services import embeddings, retrieval, vector_store
from app.services.chunking import chunk_pages

PAGES = [{"page": 1, "text": (
    "Skills\nPython, Flask, SQL, Git\n"
    "Projects\nBuilt backend endpoints using Flask and handled HTTP requests for a library app.\n"
    "Stored student records in a MySQL database and wrote joins.\n"
    "Education\nB.Tech in Computer Science, 2026")}]


@pytest.mark.integration
def test_semantic_retrieval_finds_synonym_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "chroma_dir", tmp_path / "chroma")
    chunks = chunk_pages(PAGES)
    vectors = embeddings.embed_documents([c.embedding_text for c in chunks])
    vector_store.index_chunks(1, [f"r1_c{c.index}" for c in chunks], [c.text for c in chunks], vectors,
                              [{"section": c.section, "page": c.page, "pages": "1"} for c in chunks])
    out = retrieval.retrieve_evidence(1, [{"id": 1, "name": "REST API development", "type": "mandatory"}])
    for h in out[0]["evidence"]:
        print(h["rank"], h["similarity"], h["section"], h["text"][:70])
    # "REST API" never appears in the resume, but "backend endpoints ... HTTP requests" should rank first
    assert out[0]["evidence"][0]["section"] == "projects"
