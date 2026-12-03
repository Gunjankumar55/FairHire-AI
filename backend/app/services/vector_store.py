"""ChromaDB wrapper: one collection per resume (candidate data is isolated, never mixed)."""
import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import NotFoundError

from app.core.config import settings

_clients: dict[str, "chromadb.api.ClientAPI"] = {}


class IndexNotFound(Exception):
    pass


def _client():
    path = str(settings.chroma_dir)
    if path not in _clients:
        _clients[path] = chromadb.PersistentClient(
            path=path, settings=ChromaSettings(anonymized_telemetry=False)
        )
    return _clients[path]


def collection_name(resume_id: int) -> str:
    return f"resume_{resume_id}"


def index_chunks(resume_id: int, ids: list[str], documents: list[str],
                 embeddings: list[list[float]], metadatas: list[dict]) -> None:
    client = _client()
    try:
        client.delete_collection(collection_name(resume_id))  # re-index = replace
    except NotFoundError:
        pass
    col = client.create_collection(collection_name(resume_id))
    col.add(ids=ids, documents=documents, embeddings=embeddings, metadatas=metadatas)


def query(resume_id: int, query_embedding: list[float], top_k: int) -> list[dict]:
    try:
        col = _client().get_collection(collection_name(resume_id))
    except NotFoundError as e:
        raise IndexNotFound(f"No vector index for resume {resume_id}") from e
    n = min(top_k, col.count())
    if n == 0:
        return []
    res = col.query(query_embeddings=[query_embedding], n_results=n)
    hits = []
    for rank, (cid, doc, meta, dist) in enumerate(
        zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]), start=1
    ):
        hits.append({
            "rank": rank,
            "chunk_uid": cid,
            "section": meta["section"],
            "page": meta["page"],
            "pages": meta["pages"],
            "text": doc,
            # Chroma's default metric is SQUARED L2. For unit-length vectors: cosine = 1 - d/2
            "similarity": round(1 - dist / 2, 4),
        })
    return hits
