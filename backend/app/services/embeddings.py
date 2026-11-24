"""Sentence Transformers wrapper. The model is loaded once, on first use (first run downloads it)."""
from functools import lru_cache

from app.core.config import settings

# BGE models are trained to see this prefix on SEARCH QUERIES (not on documents).
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(settings.embedding_model)


def embed_documents(texts: list[str]) -> list[list[float]]:
    vecs = _model().encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return vecs.tolist()


def embed_query(text: str) -> list[float]:
    if "bge" in settings.embedding_model.lower():
        text = BGE_QUERY_PREFIX + text
    vec = _model().encode([text], normalize_embeddings=True, show_progress_bar=False)[0]
    return vec.tolist()
