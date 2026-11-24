"""Criterion-wise retrieval: one search per job criterion, top-k chunks each (BRD: top 3).
Retrieval only finds candidate evidence. It never decides whether a criterion is met -
that is the assessment step's job (and always sees the cited text)."""
from app.core.config import settings
from app.services import embeddings, vector_store


def build_query(criterion: dict) -> str:
    desc = (criterion.get("description") or "").strip()
    return f"{criterion['name']}. {desc}" if desc else criterion["name"]


def retrieve_evidence(resume_id: int, criteria: list[dict], top_k: int | None = None) -> list[dict]:
    top_k = top_k or settings.top_k
    results = []
    for c in criteria:
        query = build_query(c)
        hits = vector_store.query(resume_id, embeddings.embed_query(query), top_k)
        results.append({
            "criterion_id": c["id"],
            "criterion": c["name"],
            "type": c["type"],
            "query": query,
            "best_similarity": hits[0]["similarity"] if hits else None,
            "evidence": hits,
        })
    return results
