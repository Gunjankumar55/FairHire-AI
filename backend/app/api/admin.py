"""System administration: users/roles, model configuration, policy and taxonomy overview."""
from datetime import datetime, timezone
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import ROLES, get_current_user, require_roles
from app.database.connection import get_db
from app.database.models import AuditEvent, Criterion, HumanDecision, Job, Resume, ScreeningRun, User
from app.responsible_ai.criteria_policy import PROHIBITED_PATTERNS
from app.services import audit

router = APIRouter(tags=["admin"])


class UserUpdate(BaseModel):
    role: str | None = Field(default=None, pattern="^(recruiter|hiring_manager|compliance|system_admin)$")
    active: bool | None = None


def _user_row(db: Session, user: User) -> dict:
    decisions = db.query(HumanDecision).filter(HumanDecision.reviewer_id == user.id).count()
    return {
        "id": user.id, "name": user.name, "email": user.email, "role": user.role,
        "active": user.active,
        "decisions_recorded": decisions,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.get("/admin/overview")
def admin_overview(user: User = Depends(require_roles("system_admin")),
                   db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.id).all()
    criteria = db.query(Criterion).all()
    criteria_names = Counter(c.name for c in criteria)
    audit_by_action = Counter(e.action for e in db.query(AuditEvent).all())
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "roles": list(ROLES),
        "users": [_user_row(db, u) for u in users],
        "counts": {
            "users": len(users),
            "active_users": sum(1 for u in users if u.active),
            "jobs": db.query(Job).count(),
            "approved_jobs": db.query(Job).filter(Job.approval_status == "approved").count(),
            "resumes": db.query(Resume).count(),
            "screenings": db.query(ScreeningRun).count(),
            "decisions": db.query(HumanDecision).count(),
            "audit_events": db.query(AuditEvent).count(),
        },
        "model_configuration": {
            "llm_provider": settings.llm_provider,
            "llm_model": settings.llm_model,
            "llm_fallback_models": settings.llm_fallback_models,
            "prompt_version": settings.prompt_version,
            "llm_timeout_seconds": settings.llm_timeout_seconds,
            "embedding_model": settings.embedding_model,
            "top_k": settings.top_k,
            "pii_engine": settings.pii_engine,
            "max_upload_mb": settings.max_upload_mb,
            "max_pages": settings.max_pages,
            "max_reanalysis": settings.max_reanalysis,
            "checkpoint_db": str(settings.checkpoint_db),
        },
        "policy": {
            "prohibited_criteria_categories": sorted(PROHIBITED_PATTERNS),
            "prohibited_patterns": {k: len(v) for k, v in PROHIBITED_PATTERNS.items()},
            "decision_options": ["shortlist", "interview", "hold", "reject"],
            "mandatory_rationale": True,
            "report_before_decision": "HTTP 409 (blocked)",
            "protected_attributes_removed_before_embedding": True,
        },
        "taxonomy": [
            {"name": name, "uses": count,
             "mandatory": sum(1 for c in criteria if c.name == name and c.type == "mandatory"),
             "preferred": sum(1 for c in criteria if c.name == name and c.type == "preferred")}
            for name, count in criteria_names.most_common()
        ],
        "audit_actions": [
            {"action": action, "count": count} for action, count in audit_by_action.most_common(15)
        ],
        "notes": [
            "Model settings are read from .env at startup and are shown read-only here.",
            "Changing a role takes effect on the user's next sign-in (tokens are re-validated).",
            "Audit exports are role-scoped: the export contains only events your role may see.",
        ],
    }


@router.patch("/admin/users/{user_id}")
def update_user(user_id: int, payload: UserUpdate,
                user: User = Depends(require_roles("system_admin")),
                db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404,
                            detail={"code": "user_not_found", "message": "User not found."})
    if target.id == user.id and (payload.active is False or
                                 (payload.role and payload.role != user.role)):
        raise HTTPException(status_code=409, detail={
            "code": "cannot_change_self",
            "message": "You cannot deactivate yourself or change your own role.",
        })
    changes = {}
    if payload.role and payload.role != target.role:
        changes["role"] = [target.role, payload.role]
        target.role = payload.role
    if payload.active is not None and payload.active != target.active:
        changes["active"] = [target.active, payload.active]
        target.active = payload.active
    if not changes:
        return {"user": _user_row(db, target), "changed": False}
    audit.record(db, user=user, action="admin.user_updated", entity_type="user",
                 entity_id=target.id, detail={"changes": changes, "email": target.email})
    db.commit()
    db.refresh(target)
    return {"user": _user_row(db, target), "changed": True,
            "note": "The affected user must sign in again for a role change to apply."}


@router.get("/admin/me")
def admin_ping(user: User = Depends(get_current_user)):
    return {"role": user.role, "is_admin": user.role == "system_admin"}
