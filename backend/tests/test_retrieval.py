import pytest
from chromadb.errors import NotFoundError

from app.core.config import settings
from app.services import embeddings, retrieval, vector_store


def test_vector_store_only_handles_missing_collection_errors(monkeypatch):
    class MissingCollectionClient:
        def get_collection(self, name):
            raise NotFoundError("missing")

    monkeypatch.setattr(vector_store, "_client", lambda: MissingCollectionClient())
    with pytest.raises(vector_store.IndexNotFound):
        vector_store.query(1, [0.0], 1)

    class BrokenClient:
        def get_collection(self, name):
            raise RuntimeError("storage unavailable")

    monkeypatch.setattr(vector_store, "_client", lambda: BrokenClient())
    with pytest.raises(RuntimeError, match="storage unavailable"):
        vector_store.query(1, [0.0], 1)


def test_vector_store_reindex_ignores_only_missing_collection(monkeypatch):
    class Collection:
        def add(self, **kwargs):
            pass

    class MissingCollectionClient:
        def delete_collection(self, name):
            raise NotFoundError("missing")

        def create_collection(self, name):
            return Collection()

    monkeypatch.setattr(vector_store, "_client", lambda: MissingCollectionClient())
    vector_store.index_chunks(1, [], [], [], [])

    class BrokenClient:
        def delete_collection(self, name):
            raise RuntimeError("storage unavailable")

    monkeypatch.setattr(vector_store, "_client", lambda: BrokenClient())
    with pytest.raises(RuntimeError, match="storage unavailable"):
        vector_store.index_chunks(1, [], [], [], [])


def test_wide_retrieval_deduplicates_and_selects_diverse_top_three(monkeypatch):
    hits = [
        {"chunk_uid": "r1_c0", "section": "projects", "similarity": 0.91,
         "text": "Built a Python service and implemented its REST API."},
        {"chunk_uid": "r1_c1", "section": "projects", "similarity": 0.90,
         "text": "  BUILT a Python service and implemented its REST API. "},
        {"chunk_uid": "r1_c2", "section": "skills", "similarity": 0.89,
         "text": "Python, SQL, REST API development."},
        {"chunk_uid": "r1_c3", "section": "experience", "similarity": 0.88,
         "text": "Implemented API validation and automated Python tests."},
        {"chunk_uid": "r1_c4", "section": "projects", "similarity": 0.87,
         "text": "Designed another service with detailed API documentation."},
        {"chunk_uid": "r1_c5", "section": "education", "similarity": 0.50,
         "text": "Completed coursework in software engineering."},
    ]
    queried = []

    def query(resume_id, vector, top_k):
        queried.append(top_k)
        return hits

    monkeypatch.setattr(settings, "top_k", 3)
    monkeypatch.setattr(settings, "retrieval_candidate_k", 10)
    monkeypatch.setattr(embeddings, "embed_query", lambda text: [0.0])
    monkeypatch.setattr(vector_store, "query", query)

    result = retrieval.retrieve_evidence(
        1, [{"id": 8, "name": "REST API", "type": "mandatory"}]
    )[0]

    assert queried == [10]
    assert result["candidate_count"] == 5
    assert len(result["candidate_evidence"]) == 5
    assert [hit["chunk_uid"] for hit in result["evidence"]] == ["r1_c0", "r1_c2", "r1_c3"]
    assert result["best_similarity"] == 0.91
