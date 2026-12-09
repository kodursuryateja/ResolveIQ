"""Authentication, password hashing and role-based access control.

Passwords use PBKDF2-HMAC-SHA256 with a per-password salt (stdlib only, no
native build dependencies).  Tokens are signed JWTs.  Permissions are always
enforced server-side; the frontend never decides what is allowed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User

PBKDF2_ROUNDS = 260_000
bearer_scheme = HTTPBearer(auto_error=False)

# --------------------------------------------------------------------------- #
# Roles & permissions
# --------------------------------------------------------------------------- #
ROLES = ("admin", "approver", "responder", "requester", "viewer")

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {
        "investigation:create",
        "investigation:read",
        "investigation:cancel",
        "investigation:resume",
        "approval:read",
        "approval:decide",
        "approval:decide_high_risk",
        "knowledge:read",
        "knowledge:write",
        "evaluation:read",
        "evaluation:run",
        "audit:read",
        "settings:read",
        "settings:write",
        "integration:check",
    },
    "approver": {
        "investigation:create",
        "investigation:read",
        "approval:read",
        "approval:decide",
        "approval:decide_high_risk",
        "knowledge:read",
        "evaluation:read",
        "audit:read",
        "settings:read",
    },
    "responder": {
        "investigation:create",
        "investigation:read",
        "investigation:cancel",
        "investigation:resume",
        "approval:read",
        "approval:decide",
        "knowledge:read",
        "knowledge:write",
        "evaluation:read",
        "evaluation:run",
        "audit:read",
        "settings:read",
        "integration:check",
    },
    "requester": {
        "investigation:create",
        "investigation:read",
        "approval:read",
        "knowledge:read",
    },
    "viewer": {"investigation:read", "knowledge:read", "evaluation:read"},
}

# Risk levels a role may approve.  High-risk actions always require approver/admin.
RISK_APPROVAL_MATRIX: dict[str, set[str]] = {
    "low": {"approver", "admin", "responder"},
    "medium": {"approver", "admin", "responder"},
    "high": {"approver", "admin"},
    "critical": {"admin"},
}


def permissions_for(role: str) -> set[str]:
    return ROLE_PERMISSIONS.get(role, set())


def has_permission(role: str, permission: str) -> bool:
    return permission in permissions_for(role)


def can_approve(role: str, risk: str) -> bool:
    return role in RISK_APPROVAL_MATRIX.get(risk, {"admin"})


# --------------------------------------------------------------------------- #
# Passwords
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algo, rounds, salt_hex, digest_hex = encoded.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# JWT
# --------------------------------------------------------------------------- #
def create_access_token(user: User) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": base64.urlsafe_b64encode(os.urandom(12)).decode(),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)
    return token, int(expires.timestamp())


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])


# --------------------------------------------------------------------------- #
# FastAPI dependencies
# --------------------------------------------------------------------------- #
def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired, please sign in again")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid authentication token")

    user = db.get(User, payload.get("sub"))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User no longer active")
    return user


def require(permission: str):
    """Dependency factory enforcing a named permission."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' lacks permission '{permission}'",
            )
        return user

    return dependency


class SlidingWindowLimiter:
    """In-process rate limiter (per worker).  Good enough for a single-node
    deployment; swap for Redis when horizontally scaling."""

    def __init__(self, limit: int, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        bucket = [t for t in self._hits.get(key, []) if now - t < self.window]
        if len(bucket) >= self.limit:
            self._hits[key] = bucket
            return False
        bucket.append(now)
        self._hits[key] = bucket
        return True


rate_limiter = SlidingWindowLimiter(settings.rate_limit_per_minute)
