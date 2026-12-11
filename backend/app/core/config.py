"""Central configuration. Secrets and tunables come from environment / .env only."""
import os
from pathlib import Path

from dotenv import load_dotenv

# backend/app/core/config.py -> project root is 3 levels up from this file's folder
PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")


class Settings:
    def __init__(self) -> None:
        self.data_dir = Path(os.getenv("DATA_DIR", PROJECT_ROOT / "data"))
        # Set this to the built React bundle (for example /app/frontend/dist) to let FastAPI
        # serve the SPA itself. Left unset in local development, where Vite runs separately.
        frontend_dist = os.getenv("FRONTEND_DIST", "").strip()
        self.frontend_dist = Path(frontend_dist) if frontend_dist else None
        self.upload_dir = self.data_dir / "uploads"
        self.database_url = os.getenv(
            "DATABASE_URL", f"sqlite:///{(self.data_dir / 'app.db').as_posix()}"
        )
        self.max_upload_mb = int(os.getenv("MAX_UPLOAD_MB", "5"))
        self.max_pages = int(os.getenv("MAX_PAGES", "5"))
        self.company_name = os.getenv("COMPANY_NAME", "FairHire AI").strip()
        # Optional API prefix (for example "/api") for single-origin deployments where FastAPI
        # also serves the React app. Empty in local development and in the test suite.
        api_prefix = os.getenv("API_PREFIX", "").strip().rstrip("/")
        if api_prefix and not api_prefix.startswith("/"):
            api_prefix = "/" + api_prefix
        self.api_prefix = api_prefix
        # Comma-separated browser origins allowed to call the API. Override this when the
        # React app is hosted somewhere other than the local Vite dev server.
        self.cors_origins = [
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if origin.strip()
        ]
        # Public candidate portal link base (the React dev server by default).
        self.frontend_base_url = os.getenv(
            "FRONTEND_BASE_URL", "http://localhost:5173"
        ).strip().rstrip("/")
        self.candidate_invite_ttl_hours = int(os.getenv("CANDIDATE_INVITE_TTL_HOURS", "168"))
        # --- RAG ---
        self.embedding_model = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
        self.chroma_dir = self.data_dir / "chroma"
        self.top_k = int(os.getenv("TOP_K", "3"))  # BRD: top 3 chunks per criterion
        self.retrieval_candidate_k = int(os.getenv("RETRIEVAL_CANDIDATE_K", "10"))
        # fewer extracted characters than this => treat as scanned/empty (no OCR in MVP)
        self.min_text_chars = 50
        # --- LLM assessment ---
        # LLM_PROVIDER: "google" (Gemini live) or "fake" (offline/tests).
        # Live demo requires Google Gemini explicitly with a valid GEMINI_API_KEY.
        self.llm_provider = os.getenv("LLM_PROVIDER", "google").strip().lower()
        # Primary Gemini model plus ordered fallbacks. Unsupported, overloaded, or rate-limited
        # models are skipped before the run is sent to manual review.
        self.llm_model = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
        self.llm_fallback_models = [
            m.strip()
            for m in os.getenv(
                "LLM_FALLBACK_MODELS", "gemini-3.1-flash-lite"
            ).split(",")
            if m.strip()
        ]
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        # Optional second provider (for example a Z.ai flash model) using an OpenAI-compatible
        # /chat/completions endpoint. When fully configured it is used automatically after the
        # primary provider fails, or as the primary when LLM_PROVIDER=backup.
        self.backup_llm_provider = os.getenv("BACKUP_LLM_PROVIDER", "").strip().lower()
        self.backup_llm_model = os.getenv("BACKUP_LLM_MODEL", "").strip()
        self.backup_llm_base_url = os.getenv("BACKUP_LLM_BASE_URL", "").strip()
        self.backup_llm_api_key = os.getenv("BACKUP_LLM_API_KEY", "")
        # HR e-mail delivery uses SMTP only; it stays simulated until SMTP is configured.
        self.smtp_host = os.getenv("SMTP_HOST", "").strip()
        self.smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self.smtp_username = os.getenv("SMTP_USERNAME", "").strip()
        self.smtp_password = os.getenv("SMTP_PASSWORD", "")
        self.smtp_from = os.getenv("SMTP_FROM", "").strip()
        self.smtp_use_ssl = os.getenv("SMTP_USE_SSL", "false").strip().lower() in (
            "1", "true", "yes", "on"
        )
        self.smtp_starttls = os.getenv("SMTP_STARTTLS", "true").strip().lower() in (
            "1", "true", "yes", "on"
        )
        self.smtp_timeout_seconds = int(os.getenv("SMTP_TIMEOUT_SECONDS", "15"))
        self.prompt_version = "assessment-v3"
        self.llm_timeout_seconds = int(os.getenv("LLM_TIMEOUT_SECONDS", "45"))
        self.llm_max_retries = int(os.getenv("LLM_MAX_RETRIES", "2"))
        # If the live model is misconfigured/unavailable, still produce deterministic evidence-based
        # results (clearly labelled) instead of leaving the recruiter with an empty run.
        self.llm_fallback_on_error = os.getenv(
            "LLM_FALLBACK_ON_ERROR", "true"
        ).strip().lower() in ("1", "true", "yes", "on")
        self.max_reanalysis = 2
        # "presidio" (default) or "regex" (fast deterministic tests; documented fallback).
        self.pii_engine = os.getenv("PII_ENGINE", "presidio").strip().lower()
        # --- LangGraph persistence ---
        self.checkpoint_db = Path(
            os.getenv("CHECKPOINT_DB", self.data_dir / "checkpoints.db")
        )
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


settings = Settings()
