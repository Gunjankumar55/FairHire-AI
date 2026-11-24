import time

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.database.connection import get_db
from app.database.models import Job, Resume, ResumeChunk, User
from app.services import rag_pipeline, retrieval, vector_store

router = APIRouter(prefix="/rag", tags=["rag"])


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


@router.post("/index/{resume_id}")
def index_resume(resume_id: int, user: User = Depends(require_roles("recruiter")),
                 db: Session = Depends(get_db)):
    """Chunk the resume, create embeddings and store them in ChromaDB."""
    resume = db.get(Resume, resume_id)
    if not resume:
        raise _err(404, "resume_not_found", "Resume not found.")
    start = time.perf_counter()
    try:
        result = rag_pipeline.index_resume(db, resume)
    except rag_pipeline.NothingToIndex as e:
        raise _err(422, "nothing_to_index", str(e))
    result["seconds"] = round(time.perf_counter() - start, 2)
    return result


@router.get("/chunks/{resume_id}")
def list_chunks(resume_id: int, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    rows = (db.query(ResumeChunk).filter(ResumeChunk.resume_id == resume_id)
            .order_by(ResumeChunk.chunk_index).all())
    return [
        {"chunk_uid": r.chunk_uid, "index": r.chunk_index, "section": r.section,
         "page": r.page, "pages": r.pages, "chars": len(r.text), "text": r.text}
        for r in rows
    ]


@router.get("/evidence")
def get_evidence(resume_id: int = Query(...), job_id: int = Query(...),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Top-3 retrieved chunks (with page + similarity) for every criterion of the job."""
    job = db.get(Job, job_id)
    if not job:
        raise _err(404, "job_not_found", "Job not found.")
    first = db.query(ResumeChunk).filter(ResumeChunk.resume_id == resume_id).first()
    if not first:
        raise _err(409, "not_indexed", "Resume is not indexed yet. Call POST /rag/index/{resume_id} first.")
    criteria = [{"id": c.id, "name": c.name, "type": c.type, "description": c.description}
                for c in job.criteria]
    try:
        results = retrieval.retrieve_evidence(resume_id, criteria)
    except vector_store.IndexNotFound:
        raise _err(409, "not_indexed", "Vector index missing. Re-run POST /rag/index/{resume_id}.")
    return {
        "resume_id": resume_id,
        "job_id": job_id,
        "job_version": job.version,
        "embedding_model": first.embedding_model,
        "results": results,
    }
