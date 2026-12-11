from sqlalchemy import create_engine
from sqlalchemy.schema import CreateTable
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


def prune_legacy_users(db) -> int:
    """Remove obsolete demo identities that no longer belong to the product.

    Older builds seeded a different demo domain (`@recruitlens.demo`) and a retired HR
    migration stub (`@fairhire.invalid`). They have no data of their own, so keeping them only
    clutters user administration. Accounts still referenced by a decision or an audit event are
    kept and left inactive instead of being deleted.
    """
    from app.database.models import (
        AuditEvent, HRCase, HRDocument, HRInterview, HumanDecision, Job, User,
    )

    references = (
        (AuditEvent, AuditEvent.actor_id),
        (HumanDecision, HumanDecision.reviewer_id),
        (Job, Job.approved_by),
        (HRCase, HRCase.offer_created_by),
        (HRCase, HRCase.offer_approved_by),
        (HRCase, HRCase.joining_created_by),
        (HRCase, HRCase.joining_approved_by),
        (HRInterview, HRInterview.updated_by),
        (HRDocument, HRDocument.updated_by),
    )

    def is_referenced(user_id: int) -> bool:
        return any(
            db.query(model).filter(column == user_id).first() is not None
            for model, column in references
        )

    removed = 0
    for candidate in db.query(User).all():
        email = (candidate.email or "").lower()
        legacy = email.endswith("@recruitlens.demo") or (
            email.endswith("@fairhire.invalid") and candidate.role not in (
                "recruiter", "hiring_manager", "hr_operations", "system_admin"
            )
        )
        if not legacy:
            continue
        if is_referenced(candidate.id):
            candidate.active = False
        else:
            db.delete(candidate)
            removed += 1
    db.flush()
    return removed


def seed_demo_users(db) -> None:
    """Create demo identities and migrate the retired Compliance/HR accounts."""
    from app.core.security import DEMO_USERS, ROLES
    from app.database.models import User

    priya = db.query(User).filter(User.email == "compliance@fairhire.demo").first()
    asha = db.query(User).filter(User.email == "hr@fairhire.demo").first()
    if priya and asha and priya.id != asha.id:
        asha.email = f"retired-asha-{asha.id}@fairhire.invalid"
        asha.name = "Retired Asha HR Operations"
        asha.role = "retired"
        asha.roles = []
        asha.active = False
        db.flush()
    if priya:
        priya.name = "Priya HR Operations"
        priya.email = "hr@fairhire.demo"
        priya.role = "hr_operations"
        priya.roles = ["hr_operations"]
        priya.active = True
    elif asha:
        asha.name = "Priya HR Operations"
        asha.role = "hr_operations"
        asha.roles = ["hr_operations"]
        asha.active = True

    db.flush()
    for spec in DEMO_USERS:
        existing = db.query(User).filter(User.email == spec["email"]).first()
        if not existing:
            db.add(User(name=spec["name"], email=spec["email"], role=spec["role"],
                        roles=[spec["role"]], active=True))
    # Deactivate accounts left with roles that are no longer supported.
    for legacy in db.query(User).filter(User.role.notin_(list(ROLES))).all():
        legacy.active = False
    for existing in db.query(User).filter(User.role.in_(list(ROLES))).all():
        if not existing.roles:
            existing.roles = [existing.role]
    prune_legacy_users(db)
    db.commit()


def seed_hr_cases(db) -> None:
    """Create HR tracking rows for screening runs created before the HR module existed."""
    from app.database.models import HRCase, HRDocument, ScreeningRun

    status_by_decision = {
        "shortlist": "shortlisted",
        "interview": "interview",
        "selected": "selected",
        "hold": "on_hold",
        "reject": "rejected",
    }
    for run in db.query(ScreeningRun).all():
        if run.hr_case:
            continue
        decision = run.decision.final_decision if run.decision else None
        case = HRCase(
            screening_run_id=run.id,
            job_id=run.job_id,
            resume_id=run.resume_id,
            application_status=status_by_decision.get(decision, "screening"),
        )
        db.add(case)
        db.flush()
        if decision == "selected":
            db.add_all([
                HRDocument(
                    hr_case_id=case.id,
                    document_type=document_type,
                    label=label,
                    status="pending",
                    required=False,
                )
                for document_type, label in (
                    ("pan", "PAN"),
                    ("aadhaar", "Aadhaar"),
                    ("education", "Educational certificates"),
                    ("experience", "Experience letters"),
                )
            ])
    db.commit()


def _ensure_columns() -> None:
    """Tiny additive migration for the demo SQLite file (no Alembic in this project)."""
    with engine.begin() as conn:
        resume_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(resumes)")
        }
        if "extra_links" not in resume_columns:
            conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN extra_links JSON")
        if "source" not in resume_columns:
            conn.exec_driver_sql(
                "ALTER TABLE resumes ADD COLUMN source VARCHAR(30) NOT NULL "
                "DEFAULT 'recruiter_upload'"
            )

        user_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(users)")
        }
        if "roles" not in user_columns:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN roles JSON")
        if "permissions" not in user_columns:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN permissions JSON")

        screening_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(screening_runs)")
        }
        for column in ("criteria_snapshot", "llm_metadata", "pipeline_stage",
                       "retrieval_candidate_k"):
            if column not in screening_columns:
                sql_type = {
                    "pipeline_stage": "VARCHAR(30)",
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

        hr_case_columns = {
            row[1]: row for row in conn.exec_driver_sql("PRAGMA table_info(hr_cases)")
        }
        if hr_case_columns and (
            "job_id" not in hr_case_columns
            or "resume_id" not in hr_case_columns
            or "screening_run_id" not in hr_case_columns
            or hr_case_columns.get("screening_run_id", [None, None, None, 0])[3]
        ):
            from app.database.models import HRCase

            create_sql = str(CreateTable(HRCase.__table__).compile(dialect=conn.dialect))
            conn.exec_driver_sql(
                create_sql.replace("CREATE TABLE hr_cases", "CREATE TABLE hr_cases_new", 1)
            )
            target_columns = [column.name for column in HRCase.__table__.columns]
            preparer = conn.dialect.identifier_preparer
            selections = []
            for name in target_columns:
                quoted = preparer.quote(name)
                if name == "job_id":
                    source = "hr_cases.job_id" if name in hr_case_columns else "screening_runs.job_id"
                    selections.append(f"COALESCE({source}, screening_runs.job_id)")
                elif name == "resume_id":
                    source = "hr_cases.resume_id" if name in hr_case_columns else "screening_runs.resume_id"
                    selections.append(f"COALESCE({source}, screening_runs.resume_id)")
                elif name in hr_case_columns:
                    selections.append(f"hr_cases.{quoted}")
                elif name in ("offer_delivery_mode", "joining_delivery_mode"):
                    selections.append("'simulated'")
                elif name == "application_source":
                    selections.append("'recruiter_upload'")
                elif name in ("applicant_name", "applicant_email", "applicant_phone",
                              "applicant_note"):
                    selections.append("''")
                else:
                    raise RuntimeError(f"Cannot migrate existing hr_cases column: {name}")
            columns_sql = ", ".join(preparer.quote(name) for name in target_columns)
            conn.exec_driver_sql(
                f"INSERT INTO hr_cases_new ({columns_sql}) "
                f"SELECT {', '.join(selections)} FROM hr_cases "
                "LEFT JOIN screening_runs ON screening_runs.id = hr_cases.screening_run_id"
            )
            conn.exec_driver_sql("DROP TABLE hr_cases")
            conn.exec_driver_sql("ALTER TABLE hr_cases_new RENAME TO hr_cases")
            for index in HRCase.__table__.indexes:
                index.create(conn, checkfirst=True)

        for table, columns in (
            ("hr_cases", ("offer_delivery_mode", "joining_delivery_mode")),
            ("hr_interviews", ("delivery_mode",)),
            ("hr_documents", ("delivery_mode",)),
        ):
            existing_columns = {
                row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")
            }
            for column in columns:
                if column not in existing_columns:
                    conn.exec_driver_sql(
                        f"ALTER TABLE {table} ADD COLUMN {column} "
                        "VARCHAR(20) NOT NULL DEFAULT 'simulated'"
                    )

        job_link_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(job_application_invites)")
        }
        if job_link_columns and "token_value" not in job_link_columns:
            conn.exec_driver_sql(
                "ALTER TABLE job_application_invites ADD COLUMN token_value "
                "VARCHAR(120) NOT NULL DEFAULT ''"
            )

        hr_case_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(hr_cases)")
        }
        for column, sql_type in (
            ("applicant_name", "VARCHAR(200) NOT NULL DEFAULT ''"),
            ("applicant_email", "VARCHAR(200) NOT NULL DEFAULT ''"),
            ("applicant_phone", "VARCHAR(40) NOT NULL DEFAULT ''"),
            ("applicant_note", "TEXT NOT NULL DEFAULT ''"),
            ("application_source", "VARCHAR(30) NOT NULL DEFAULT 'recruiter_upload'"),
            ("screening_excluded", "BOOLEAN NOT NULL DEFAULT 0"),
        ):
            if column not in hr_case_columns:
                conn.exec_driver_sql(
                    f"ALTER TABLE hr_cases ADD COLUMN {column} {sql_type}"
                )

        offer_letter_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(offer_letters)")
        }
        if "details" not in offer_letter_columns:
            conn.exec_driver_sql("ALTER TABLE offer_letters ADD COLUMN details JSON")

        outbox_columns = {
            row[1] for row in conn.exec_driver_sql("PRAGMA table_info(outbox_messages)")
        }
        if outbox_columns and "attachment_filename" not in outbox_columns:
            conn.exec_driver_sql(
                "ALTER TABLE outbox_messages ADD COLUMN attachment_filename "
                "VARCHAR(200) NOT NULL DEFAULT ''"
            )
        if outbox_columns and "attachment_data" not in outbox_columns:
            conn.exec_driver_sql("ALTER TABLE outbox_messages ADD COLUMN attachment_data BLOB")


def refresh_stale_advisories(db) -> int:
    """Recompute advisory wording saved by older builds.

    Only runs that still carry the retired "verify blocking errors" phrasing are refreshed. The
    frozen report JSON is not touched, so completed decisions keep their own record.
    """
    from app.database.models import ScreeningRun
    from app.services import scoring

    stale_markers = (
        "preliminary signal",
        "verify the blocking",
        "pause for review",
        "continue to human review",
    )
    updated = 0
    runs = db.query(ScreeningRun).all()
    for run in runs:
        recommendation = run.ai_recommendation or {}
        combined = f"{recommendation.get('label', '')} {recommendation.get('text', '')}".lower()
        if not any(marker in combined for marker in stale_markers):
            continue
        coverage = run.evidence_coverage_detail
        if not coverage:
            continue
        run.ai_recommendation = scoring.recommend(
            coverage, run.validation or {}, recommendation.get("model_conclusion") or ""
        )
        updated += 1
    if updated:
        db.commit()
    return updated


def init_db() -> None:
    from app.database import models  # noqa: F401  (registers tables on Base)

    Base.metadata.create_all(engine)
    _ensure_columns()
    db = SessionLocal()
    try:
        seed_demo_users(db)
        seed_hr_cases(db)
        refresh_stale_advisories(db)
    finally:
        db.close()
