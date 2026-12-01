import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import create_token
from app.database import models  # noqa: F401
from app.database.connection import Base, get_db, seed_demo_users
from app.database.models import User
from app.main import app
from app.services import embeddings, vector_store
from tests.helpers import fake_embed


@pytest.fixture
def db_session_factory(tmp_path, monkeypatch):
    """Throw-away in-memory DB shared by API requests and the LangGraph nodes."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    seed_db = TestingSession()
    seed_demo_users(seed_db)
    seed_db.close()

    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    monkeypatch.setattr(settings, "chroma_dir", tmp_path / "chroma")
    monkeypatch.setattr(settings, "checkpoint_db", tmp_path / "checkpoints.db")
    monkeypatch.setattr(settings, "llm_provider", "fake")
    monkeypatch.setattr(settings, "pii_engine", "regex")
    # Never let credentials from a developer's .env make API tests send real email.
    for name in (
        "smtp_host",
        "smtp_username",
        "smtp_password",
        "smtp_from",
        "brevo_api_key",
        "brevo_sender_email",
    ):
        monkeypatch.setattr(settings, name, "")
    # fast deterministic embeddings instead of downloading the real model
    monkeypatch.setattr(embeddings, "embed_documents", lambda texts: [fake_embed(t) for t in texts])
    monkeypatch.setattr(embeddings, "embed_query", fake_embed)
    # vector store caches clients by path; clear so each test gets a fresh directory
    vector_store._clients.clear()
    yield TestingSession
    app.dependency_overrides.clear()
    vector_store._clients.clear()


def _token_for(factory, role: str) -> str:
    db = factory()
    try:
        user = db.query(User).filter(User.role == role).first()
        return create_token(user)
    finally:
        db.close()


@pytest.fixture
def client(db_session_factory):
    """Authenticated as the demo recruiter by default."""
    headers = {"Authorization": f"Bearer {_token_for(db_session_factory, 'recruiter')}"}
    return TestClient(app, headers=headers)


@pytest.fixture
def anon_client(db_session_factory):
    return TestClient(app)


@pytest.fixture
def headers_for(db_session_factory):
    def make(role: str) -> dict:
        return {"Authorization": f"Bearer {_token_for(db_session_factory, role)}"}

    return make
