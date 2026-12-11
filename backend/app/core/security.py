"""Demo authentication for the FairHire AI prototype.

This is intentionally simple and is NOT production authentication:
  * demo users sign in by e-mail only (no password)
  * the backend issues an HMAC-signed bearer token containing user id, role and expiry
  * every protected endpoint re-checks the token and the role stored in the database

The frontend only *displays* the role; permissions are always enforced here.
"""
import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import get_db
from app.database.models import User

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

_AUTH_SECRET = os.getenv("AUTH_SECRET", "dev-only-insecure-secret-change-me").encode()
TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", "43200"))  # 12h demo session

ROLES = ("recruiter", "hiring_manager", "hr_operations", "system_admin")

RESOURCES = {
    "users_settings": "Users & settings",
    "jobs_criteria": "Jobs & criteria",
    "candidates_resumes": "Candidates & resumes",
    "screenings_reports": "Screenings & reports",
    "audit_logs": "Audit logs",
    "compliance_governance": "Governance & review",
    "hr_operations": "HR operations",
}
ROLE_PERMISSIONS = {
    "recruiter": {
        "jobs_criteria": ("read", "write", "delete"),
        "candidates_resumes": ("read", "write"),
        "screenings_reports": ("read", "write", "delete"),
        "audit_logs": ("read",),
    },
    "hiring_manager": {
        "jobs_criteria": ("read", "write"),
        "candidates_resumes": ("read",),
        "screenings_reports": ("read",),
        "audit_logs": ("read",),
    },
    "hr_operations": {
        "jobs_criteria": ("read", "delete"),
        "candidates_resumes": ("read",),
        "screenings_reports": ("read", "delete"),
        "audit_logs": ("read",),
        "hr_operations": ("read", "write"),
        "compliance_governance": ("read", "write"),
    },
    "system_admin": {
        resource: ("read", "write", "delete") for resource in RESOURCES
    },
}
PERMISSION_ACTIONS = ("read", "write", "delete")

DEMO_USERS = [
    {"name": "Riya Recruiter", "email": "recruiter@fairhire.demo", "role": "recruiter"},
    {"name": "Mohan Hiring Manager", "email": "manager@fairhire.demo", "role": "hiring_manager"},
    {"name": "Priya HR Operations", "email": "hr@fairhire.demo", "role": "hr_operations"},
    {"name": "Arun Administrator", "email": "admin@fairhire.demo", "role": "system_admin"},
]


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _b64d(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def create_token(user: User) -> str:
    payload = {
        "sub": user.id,
        "role": user.role,
        "roles": user_roles(user),
        "email": user.email,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64e(hmac.new(_AUTH_SECRET, body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def decode_token(token: str) -> dict | None:
    try:
        body, sig = token.split(".", 1)
        expected = _b64e(hmac.new(_AUTH_SECRET, body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_b64d(body))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def _unauthorized(message: str = "Valid bearer token required.") -> HTTPException:
    return HTTPException(
        status_code=401,
        detail={"code": "unauthorized", "message": message},
        headers={"WWW-Authenticate": "Bearer"},
    )

def user_roles(user: User) -> list[str]:
    roles = list(user.roles or []) if hasattr(user, "roles") else []
    if not roles and user.role:
        roles = [user.role]
    return list(dict.fromkeys(role for role in roles if role in ROLES))


def has_role(user: User, role: str) -> bool:
    return role in user_roles(user)


def effective_permissions(user: User) -> dict[str, list[str]]:
    if user.permissions is not None:
        return {
            resource: sorted({
                action for action in (user.permissions.get(resource) or [])
                if action in PERMISSION_ACTIONS
            })
            for resource in RESOURCES
        }
    permissions = {resource: set() for resource in RESOURCES}
    for role in user_roles(user):
        for resource, actions in ROLE_PERMISSIONS[role].items():
            permissions[resource].update(actions)
    return {resource: sorted(actions) for resource, actions in permissions.items()}


def _request_resource(path: str) -> str | None:
    # Candidate communication is a shared recruiter/HR task. The endpoint itself restricts the
    # allowed roles, so it must not be blocked by the screening-write permission here.
    if path.startswith("/screenings/") and "/communication/" in path:
        return None
    # Closing/reopening a job is a lifecycle action shared by recruiters and HR Operations, not a
    # criteria edit. The endpoint enforces its own role list.
    if path.startswith("/jobs/") and path.endswith(
        ("/close", "/reopen", "/application-link")
    ):
        return None
    # Candidate invite/portal management is shared by recruiters and HR Operations. The endpoints
    # enforce their own role list; mapping to hr_operations would wrongly block recruiters.
    if path.startswith("/hr/cases/") and path.endswith(("/invite", "/portal")):
        return None
    if path.startswith("/hr/candidate-requests"):
        return None
    if path == "/hr/approvals" or (
        path.startswith("/hr/")
        and path.endswith(("/offer/approve", "/joining-letter/approve"))
    ):
        return "jobs_criteria"
    if path.startswith("/hr"):
        return "hr_operations"
    if path.startswith(("/admin", "/users")):
        return "users_settings"
    if path.startswith("/jobs"):
        return "jobs_criteria"
    if path.startswith(("/resumes", "/rag")):
        return "candidates_resumes"
    if path.startswith(("/screenings", "/dashboard")):
        return "screenings_reports"
    if path.startswith("/audit-logs"):
        return "audit_logs"
    if path.startswith("/compliance"):
        return "compliance_governance"
    return None


def _request_action(method: str) -> str | None:
    if method in ("GET", "HEAD"):
        return "read"
    if method in ("POST", "PUT", "PATCH"):
        return "write"
    if method == "DELETE":
        return "delete"
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        raise _unauthorized("Missing bearer token.")
    payload = decode_token(header[7:].strip())
    if not payload:
        raise _unauthorized("Invalid or expired token.")
    user = db.get(User, payload.get("sub"))
    if not user or not user.active:
        raise _unauthorized("User no longer exists or is inactive.")
    # Roles are re-read from the DB, so a stale token cannot keep revoked permissions.
    token_roles = payload.get("roles", [payload.get("role")])
    if user.role != payload.get("role") or set(user_roles(user)) != set(token_roles or []):
        raise _unauthorized("Token roles are stale. Please sign in again.")
    path = request.url.path
    if settings.api_prefix and path.startswith(settings.api_prefix):
        path = path[len(settings.api_prefix):] or "/"
    resource = _request_resource(path)
    action = _request_action(request.method)
    if resource and action not in effective_permissions(user)[resource]:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "permission_denied",
                "message": f"Your assigned roles do not allow {action} access to "
                           f"{RESOURCES[resource]}.",
            },
        )
    return user


def require_roles(*roles: str, allow_admin: bool = True):
    """FastAPI dependency factory. Missing/invalid token -> 401, wrong role -> 403."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        assigned = user_roles(user)
        if not any(role in assigned for role in roles) and not (
            allow_admin and "system_admin" in assigned
        ):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "forbidden",
                    "message": f"None of the assigned roles ({', '.join(assigned)}) is allowed. "
                               f"Required: {', '.join(roles)}.",
                },
            )
        return user

    return dependency
