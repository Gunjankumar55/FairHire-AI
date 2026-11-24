from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


# check_same_thread=False: FastAPI serves requests from a thread pool.
engine = create_engine(settings.database_url, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False)


def get_db():
    """FastAPI dependency: one DB session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def seed_demo_users(db) -> None:
    """Create the three demo identities once. There are no passwords by design."""
    from app.core.security import DEMO_USERS
    from app.database.models import User

    for spec in DEMO_USERS:
        if not db.query(User).filter(User.email == spec["email"]).first():
            db.add(User(name=spec["name"], email=spec["email"], role=spec["role"], active=True))
    db.commit()


def init_db() -> None:
    from app.database import models  # noqa: F401  (registers tables on Base)

    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        seed_demo_users(db)
    finally:
        db.close()
