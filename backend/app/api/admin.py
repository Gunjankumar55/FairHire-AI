"""System administration: users, role permissions, model configuration, and policy overview."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    PERMISSION_ACTIONS, RESOURCES, ROLE_PERMISSIONS, ROLES, effective_permissions, has_role,
    require_roles, user_roles,
)
from app.database.connection import get_db
from app.database.models import AuditEvent, HumanDecision, Job, Resume, ScreeningRun, User
from app.responsible_ai.criteria_policy import PROHIBITED_PATTERNS
from app.services import audit, mail_delivery

router = APIRouter(tags=["admin"])

ROLE_INFO = {
    "recruiter": (
        "Recruiter",
        "Screens candidates, records the final outcome, and prepares candidate e-mail.",
    ),
    "hiring_manager": (
        "Hiring manager",
        "Approves job criteria and offer/joining letters, and reviews the evidence.",
    ),
    "hr_operations": (
        "HR Operations",
        "Coordinates interviews, documents, offers, onboarding, and candidate communication.",
    ),
    "system_admin": (
        "System administrator",
        "Manages people and permissions, audit history, and system settings.",
    ),
}


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permissions: dict[str, list[str]] | None = None
    active: bool | None = None


def _user_row(db: Session, user: User) -> dict:
    decisions = db.query(HumanDecision).filter(HumanDecision.reviewer_id == user.id).count()
    assigned_roles = user_roles(user)
    return {
        "id": user.id, "name": user.name, "email": user.email,
        "role": user.role,
        "roles": assigned_roles,
        "role_label": " · ".join(
            ROLE_INFO.get(role, (role,))[0] for role in assigned_roles
        ) or "No active role",
        "legacy": user.role not in ROLES,
        "permissions": effective_permissions(user),
        "active": user.active,
        "decisions_recorded": decisions,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.get("/admin/overview")
def admin_overview(user: User = Depends(require_roles("system_admin")),
                   db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.id).all()
    audit_actions = {}
    for event in db.query(AuditEvent.action).all():
        audit_actions[event[0]] = audit_actions.get(event[0], 0) + 1
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "resources": RESOURCES,
        "permission_actions": list(PERMISSION_ACTIONS),
        "roles": [
            {
                "key": role,
                "label": ROLE_INFO[role][0],
                "summary": ROLE_INFO[role][1],
                "default_permissions": {
                    resource: sorted(actions)
                    for resource, actions in ROLE_PERMISSIONS[role].items()
                },
            }
            for role in ROLES
        ],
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
            "llm_fallback_on_error": settings.llm_fallback_on_error,
            "gemini_api_key_configured": bool(settings.gemini_api_key),
            "backup_llm_provider": settings.backup_llm_provider or "not configured",
            "backup_llm_model": settings.backup_llm_model or "not configured",
            "backup_llm_base_url": settings.backup_llm_base_url or "not configured",
            "backup_llm_key_configured": bool(settings.backup_llm_api_key),
            "prompt_version": settings.prompt_version,
            "llm_timeout_seconds": settings.llm_timeout_seconds,
            "embedding_model": settings.embedding_model,
            "top_k": settings.top_k,
            "retrieval_candidate_k": settings.retrieval_candidate_k,
            "pii_engine": settings.pii_engine,
            "max_upload_mb": settings.max_upload_mb,
            "max_pages": settings.max_pages,
            "max_reanalysis": settings.max_reanalysis,
            "checkpoint_db": str(settings.checkpoint_db),
        },
        "policy": {
            "prohibited_criteria_categories": sorted(PROHIBITED_PATTERNS),
            "prohibited_patterns": {k: len(v) for k, v in PROHIBITED_PATTERNS.items()},
            "decision_options": {
                "shortlist": "Shortlist for next round",
                "interview": "Interview",
                "selected": "Selected",
                "hold": "On hold",
                "reject": "Reject",
            },
            "mandatory_rationale": True,
            "report_before_decision": "HTTP 409 (blocked)",
            "protected_attributes_removed_before_embedding": True,
        },
        "audit_actions": [
            {"action": action, "count": count}
            for action, count in sorted(audit_actions.items(), key=lambda row: row[1], reverse=True)[:15]
        ],
        "notes": [
            "Model settings are read from .env at startup and are shown read-only here.",
            "Resource permissions are stored per user and take effect immediately.",
            "Non-admin CSV exports contain only the signed-in user's own actions; administrators can export all events.",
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
    current_roles = user_roles(target)
    if target.id == user.id and payload.active is False:
        raise HTTPException(status_code=409, detail={
            "code": "cannot_change_self",
            "message": "You cannot deactivate your own administrator account.",
        })

    will_be_active = target.active if payload.active is None else payload.active
    if "system_admin" in current_roles and not will_be_active:
        other_admins = (
            db.query(User).filter(User.id != target.id, User.active.is_(True)).all()
        )
        if not any(has_role(other, "system_admin") for other in other_admins):
            raise HTTPException(status_code=409, detail={
                "code": "last_system_admin",
                "message": "At least one active system administrator must remain.",
            })

    requested_permissions = None
    if payload.permissions is not None:
        invalid_resources = set(payload.permissions) - set(RESOURCES)
        invalid_actions = {
            action
            for actions in payload.permissions.values()
            for action in actions
            if action not in PERMISSION_ACTIONS
        }
        if invalid_resources or invalid_actions:
            raise HTTPException(status_code=422, detail={
                "code": "invalid_permissions",
                "message": "Choose a known resource and the read, write, or delete actions.",
            })
        requested_permissions = {
            resource: sorted(set(payload.permissions.get(resource) or []))
            for resource in RESOURCES
        }
        if target.id == user.id and not {"read", "write"}.issubset(
            requested_permissions["users_settings"]
        ):
            raise HTTPException(status_code=409, detail={
                "code": "admin_access_required",
                "message": "Your own account must retain read and write access to Users & settings.",
            })

    changes = {}
    if requested_permissions is not None and requested_permissions != effective_permissions(target):
        changes["permissions"] = [effective_permissions(target), requested_permissions]
        target.permissions = requested_permissions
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
            "note": "Permission changes take effect immediately."}


@router.get("/admin/me")
def admin_ping(user: User = Depends(require_roles("system_admin"))):
    return {"role": user.role, "roles": user_roles(user), "is_admin": has_role(user, "system_admin")}
