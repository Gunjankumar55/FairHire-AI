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
        self.upload_dir = self.data_dir / "uploads"
        self.database_url = os.getenv(
            "DATABASE_URL", f"sqlite:///{(self.data_dir / 'app.db').as_posix()}"
        )
        self.max_upload_mb = int(os.getenv("MAX_UPLOAD_MB", "5"))
        self.max_pages = int(os.getenv("MAX_PAGES", "5"))
        # fewer extracted characters than this => treat as scanned/empty (no OCR in MVP)
        self.min_text_chars = 50
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


settings = Settings()
