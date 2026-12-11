import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import (admin, applications, auth, compliance, hr, jobs, labs, portal, rag,
                     resumes, rubrics, screenings)
from app.database.connection import init_db

logger = logging.getLogger("uvicorn.error")
logger.setLevel(logging.INFO)


class _HideModelProbe(logging.Filter):
    """The UI/key-checkers sometimes probe /v1/models. It is not a FairHire route; hide the noise."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "/v1/models" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_HideModelProbe())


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
app.include_router(hr.router)
app.include_router(portal.router)
app.include_router(applications.router)
app.include_router(rubrics.router)
app.include_router(admin.router)
app.include_router(labs.router)


@app.middleware("http")
async def request_timing(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    if request.url.path != "/v1/models":
        logger.info(
            "%s %s -> %s in %.1f ms",
            request.method, request.url.path, response.status_code, elapsed_ms,
        )
    return response


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok"}
