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
    """Create the four demo identities once. There are no passwords by design."""
    from app.core.security import DEMO_USERS, ROLES
    from app.database.models import User

    for spec in DEMO_USERS:
        existing = db.query(User).filter(User.email == spec["email"]).first()
        if not existing:
            db.add(User(name=spec["name"], email=spec["email"], role=spec["role"],
                        roles=[spec["role"]], active=True))
    # Older demo databases may still contain the retired "reviewer" identity. Deactivate any
    # account whose role no longer exists so it cannot sign in with broken permissions.
    for legacy in db.query(User).filter(User.role.notin_(list(ROLES))).all():
        legacy.active = False
    for existing in db.query(User).filter(User.role.in_(list(ROLES))).all():
        if not existing.roles:
            existing.roles = [existing.role]
    db.commit()


def _ensure_columns() -> None:
    """Tiny additive migration for the demo SQLite file (no Alembic in this project)."""
    with engine.begin() as conn:
        resume_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(resumes)")
        }
        if "extra_links" not in resume_columns:
            conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN extra_links JSON")

        user_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(users)")
        }
        if "roles" not in user_columns:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN roles JSON")

        screening_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(screening_runs)")
        }
        for column in ("criteria_snapshot", "llm_metadata", "pipeline_stage",
                       "pipeline_stage_note", "retrieval_candidate_k"):
            if column not in screening_columns:
                sql_type = {
                    "pipeline_stage": "VARCHAR(30)",
                    "pipeline_stage_note": "TEXT NOT NULL DEFAULT ''",
                    "retrieval_candidate_k": "INTEGER NOT NULL DEFAULT 10",
                }.get(column, "JSON")
                conn.exec_driver_sql(
                    f"ALTER TABLE screening_runs ADD COLUMN {column} {sql_type}"
                )

        assessment_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(assessments)")
        }
        if "contradictory_evidence" not in assessment_columns:
            conn.exec_driver_sql(
                "ALTER TABLE assessments ADD COLUMN contradictory_evidence BOOLEAN NOT NULL DEFAULT 0"
            )


def init_db() -> None:
    from app.database import models  # noqa: F401  (registers tables on Base)

    Base.metadata.create_all(engine)
    _ensure_columns()
    db = SessionLocal()
    try:
        seed_demo_users(db)
    finally:
        db.close()
