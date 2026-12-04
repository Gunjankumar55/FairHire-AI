"""Append-only audit trail for meaningful workflow actions (BRD 5.7)."""
from sqlalchemy.orm import Session

from app.database.models import AuditEvent, User


def record(
    db: Session,
    *,
    user: User | None,
    action: str,
    entity_type: str = "",
    entity_id: int | str = "",
    outcome: str = "success",
    correlation_id: str = "",
    detail: dict | None = None,
    actor_role: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_id=user.id if user else None,
        actor_role=actor_role or (user.role if user else "system"),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        outcome=outcome,
        correlation_id=correlation_id,
        detail=detail or {},
    )
    db.add(event)
    return event
