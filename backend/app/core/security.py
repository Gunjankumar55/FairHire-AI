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

from app.database.connection import get_db
from app.database.models import User

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

_AUTH_SECRET = os.getenv("AUTH_SECRET", "dev-only-insecure-secret-change-me").encode()
TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", "43200"))  # 12h demo session

ROLES = ("recruiter", "hiring_manager", "compliance", "system_admin")

DEMO_USERS = [
    {"name": "Riya Recruiter", "email": "recruiter@fairhire.demo", "role": "recruiter"},
    {"name": "Mohan Hiring Manager", "email": "manager@fairhire.demo", "role": "hiring_manager"},
    {"name": "Priya Compliance", "email": "compliance@fairhire.demo", "role": "compliance"},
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
    # The role is re-read from the DB, so a tampered/stale token cannot escalate privileges.
    if user.role != payload.get("role"):
        raise _unauthorized("Token role is stale. Please sign in again.")
    return user


def require_roles(*roles: str):
    """FastAPI dependency factory. Missing/invalid token -> 401, wrong role -> 403."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "forbidden",
                    "message": f"Role '{user.role}' is not allowed. Required: {', '.join(roles)}.",
                },
            )
        return user

    return dependency
