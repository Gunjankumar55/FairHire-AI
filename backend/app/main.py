from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, auth, compliance, jobs, labs, rag, resumes, screenings
from app.database.connection import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="FairHire AI — Responsible Recruitment Screening Assistant",
    version="0.1.0",
    description="Evidence-grounded, bias-aware, human-in-the-loop screening support.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],  # React dev server
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(jobs.router)
app.include_router(resumes.router)
app.include_router(rag.router)
app.include_router(screenings.router)
app.include_router(compliance.router)
app.include_router(admin.router)
app.include_router(labs.router)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok"}
