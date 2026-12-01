"""Index a parsed resume: chunk -> embed -> store (SQL for audit, Chroma for search)."""
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.models import Resume, ResumeChunk
from app.responsible_ai.protected import exclude_protected_attributes
from app.services import embeddings, vector_store
from app.services.chunking import chunk_pages


class NothingToIndex(Exception):
    pass


def index_resume(db: Session, resume: Resume) -> dict:
    # The standalone /rag/index endpoint must apply the same BRD 5.5 protection as the screening
    # workflow, otherwise protected/proxy attributes could be embedded through this path.
    protected = exclude_protected_attributes(resume.pages or [])
    chunks = chunk_pages(protected.pages)
    if not chunks:
        raise NothingToIndex("No chunks could be created from this resume.")

    vectors = embeddings.embed_documents([c.embedding_text for c in chunks])
    uids = [f"r{resume.id}_c{c.index}" for c in chunks]
    vector_store.index_chunks(
        resume_id=resume.id,
        ids=uids,
        documents=[c.text for c in chunks],
        embeddings=vectors,
        metadatas=[
            {"section": c.section, "page": c.page, "pages": ",".join(map(str, c.pages))}
            for c in chunks
        ],
    )

    db.query(ResumeChunk).filter(ResumeChunk.resume_id == resume.id).delete()
    for c, uid in zip(chunks, uids):
        db.add(ResumeChunk(
            resume_id=resume.id, chunk_uid=uid, chunk_index=c.index, section=c.section,
            page=c.page, pages=",".join(map(str, c.pages)), text=c.text,
            embedding_model=settings.embedding_model,
        ))
    db.commit()
    return {
        "resume_id": resume.id,
        "chunks_indexed": len(chunks),
        "embedding_model": settings.embedding_model,
        "dimensions": len(vectors[0]),
        "privacy": protected.metadata,
    }
