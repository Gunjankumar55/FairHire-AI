"""Demo login and user listing. See app/core/security.py for the token/permission model."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.security import (
    DEMO_USERS, create_token, effective_permissions, get_current_user, require_roles, user_roles,
)
from app.database.connection import get_db
from app.database.models import User
from app.services import audit

router = APIRouter(tags=["auth"])


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str
    roles: list[str]
    permissions: dict[str, list[str]] = Field(default_factory=dict)


def _user_payload(user: User) -> dict:
    """Serialize the effective, DB-backed permissions so the UI can mirror the API."""
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "roles": user_roles(user),
        "permissions": effective_permissions(user),
    }


class LoginOut(BaseModel):
    token: str
    token_type: str = "bearer"
    user: UserOut
    demo: bool = True


@router.post("/auth/login", response_model=LoginOut)
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.strip().lower()).first()
    if not user or not user.active:
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_demo_user", "message": "Unknown or inactive demo user."},
        )
    audit.record(db, user=user, action="login", entity_type="user", entity_id=user.id)
    db.commit()
    return LoginOut(token=create_token(user), user=_user_payload(user))


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_payload(user)


@router.get("/users", response_model=list[UserOut])
def list_users(user: User = Depends(require_roles("system_admin")), db: Session = Depends(get_db)):
    return [_user_payload(row) for row in db.query(User).order_by(User.id).all()]


@router.get("/auth/demo-users")
def demo_users():
    """Public list of seeded demo identities so the login screen can offer choices.
    No secrets are exposed: these are synthetic local users with no password."""
    return {"environment": "demo", "users": DEMO_USERS}
