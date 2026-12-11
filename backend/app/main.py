import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import (admin, applications, auth, compliance, hr, jobs, labs, portal, rag,
                     resumes, rubrics, screenings)
from app.core.config import settings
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
    if settings.frontend_dist:
        logger.info(
            "Serving frontend from %s with API prefix %r",
            settings.frontend_dist, settings.api_prefix or "(none)",
        )
        if not settings.api_prefix:
            logger.warning(
                "FRONTEND_DIST is set without API_PREFIX; SPA routes like /jobs can collide "
                "with API routes. Set API_PREFIX=/api for single-origin deployments."
            )
        if not os.getenv("AUTH_SECRET"):
            logger.warning(
                "AUTH_SECRET is not set; the demo signing key must not be used in deployment."
            )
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
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (
    auth.router,
    jobs.router,
    resumes.router,
    rag.router,
    screenings.router,
    compliance.router,
    hr.router,
    portal.router,
    applications.router,
    rubrics.router,
    admin.router,
    labs.router,
):
    app.include_router(router, prefix=settings.api_prefix)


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


# --- Optional single-origin deployment -------------------------------------------------------
# When FRONTEND_DIST points at a Vite build, serve the SPA from FastAPI so one container hosts
# both the API and the React app. In local development the variable is unset and Vite keeps
# serving the frontend with its own dev server.
if settings.frontend_dist and settings.frontend_dist.is_dir():
    _frontend_dist = settings.frontend_dist.resolve()
    _assets = _frontend_dist / "assets"
    if _assets.is_dir():
        app.mount("/assets", StaticFiles(directory=_assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        # Unmatched API paths must stay 404 JSON, not silently return the SPA shell.
        api_root = settings.api_prefix.lstrip("/")
        if settings.api_prefix and (full_path == api_root or full_path.startswith(api_root + "/")):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (_frontend_dist / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(_frontend_dist):
            return FileResponse(candidate)
        return FileResponse(_frontend_dist / "index.html")
