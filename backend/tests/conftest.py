import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.database import models  # noqa: F401
from app.database.connection import Base, get_db
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """TestClient backed by a throw-away in-memory DB and temp upload folder."""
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
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    yield TestClient(app)
    app.dependency_overrides.clear()
