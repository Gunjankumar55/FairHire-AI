"""Criterion-wise retrieval: one search per job criterion, top-k chunks each (BRD: top 3).
Retrieval only finds candidate evidence. It never decides whether a criterion is met -
that is the assessment step's job (and always sees the cited text)."""
import re
from difflib import SequenceMatcher

from app.core.config import settings
from app.services import embeddings, vector_store


def _normalise_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _deduplicate(hits: list[dict]) -> list[dict]:
    unique = []
    normalized = []
    for rank, hit in enumerate(hits, start=1):
        text = _normalise_text(hit.get("text", ""))
        if any(text == previous or (
            min(len(text), len(previous)) >= 40
            and SequenceMatcher(None, text, previous, autojunk=False).ratio() >= 0.94
        ) for previous in normalized):
            continue
        item = {**hit, "retrieval_rank": hit.get("rank", rank)}
        unique.append(item)
        normalized.append(text)
    return unique


def _select_diverse(hits: list[dict], top_k: int) -> list[dict]:
    remaining = list(hits)
    selected = []
    while remaining and len(selected) < top_k:
        best_similarity = remaining[0].get("similarity", 0.0)
        sections = {hit.get("section") for hit in selected}
        choice = next(
            (hit for hit in remaining
             if hit.get("section") not in sections
             and hit.get("similarity", 0.0) >= best_similarity - 0.05),
            remaining[0],
        )
        selected.append(choice)
        remaining.remove(choice)
    return selected


def build_query(criterion: dict) -> str:
    desc = (criterion.get("description") or "").strip()
    return f"{criterion['name']}. {desc}" if desc else criterion["name"]


def retrieve_evidence(resume_id: int, criteria: list[dict], top_k: int | None = None) -> list[dict]:
    top_k = settings.top_k if top_k is None else top_k
    candidate_k = max(top_k, settings.retrieval_candidate_k)
    results = []
    for c in criteria:
        query = build_query(c)
        raw_hits = vector_store.query(resume_id, embeddings.embed_query(query), candidate_k)
        candidate_evidence = _deduplicate(raw_hits)
        evidence = _select_diverse(candidate_evidence, top_k)
        results.append({
            "criterion_id": c["id"],
            "criterion": c["name"],
            "type": c["type"],
            "query": query,
            "best_similarity": raw_hits[0]["similarity"] if raw_hits else None,
            "candidate_count": len(candidate_evidence),
            "candidate_evidence": candidate_evidence,
            "evidence": evidence,
        })
    return results
