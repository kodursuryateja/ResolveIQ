"""Authentication, password hashing, sessions and role-based access control.

Passwords use PBKDF2-HMAC-SHA256 with a per-password salt (stdlib only, no
native build dependencies).  Tokens are signed JWTs with a server-side session
record so logout, deactivation and password changes can revoke access.

Permissions are always enforced server-side; the frontend never decides what is
allowed.  Tenant isolation is enforced in the routers with the helpers in
``app.services.access``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User, UserSession

PBKDF2_ROUNDS = 260_000
bearer_scheme = HTTPBearer(auto_error=False)

# --------------------------------------------------------------------------- #
# Roles & permissions
# --------------------------------------------------------------------------- #
# The five product roles.  Public registration can only ever create a customer.
ROLES = ("customer", "admin", "responder", "approver", "vendor")
SELF_REGISTER_ROLE = "customer"
PRIVILEGED_ROLES = {"admin", "responder", "approver", "vendor"}
LEGACY_ROLE_ALIASES = {"requester": "customer", "viewer": "customer"}

_ALL_PERMISSIONS = {
    "investigation:create",
    "investigation:read",
    "investigation:cancel",
    "investigation:resume",
    "investigation:assign",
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
    "user:read",
    "user:manage",
    "role:assign",
    "org:manage",
    "session:manage",
    "notification:read",
    "profile:read",
    "profile:write",
    "billing:read",
    "billing:manage",
    "vendor:read",
    "vendor:manage",
    "request:comment",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "customer": {
        "investigation:create",
        "investigation:read",
        "investigation:cancel",
        "approval:read",
        "knowledge:read",
        "notification:read",
        "profile:read",
        "profile:write",
        "request:comment",
        "billing:read",
    },
    "responder": {
        "investigation:create",
        "investigation:read",
        "investigation:cancel",
        "investigation:resume",
        "investigation:assign",
        "approval:read",
        "approval:decide",
        "knowledge:read",
        "knowledge:write",
        "evaluation:read",
        "evaluation:run",
        "audit:read",
        "settings:read",
        "integration:check",
        "notification:read",
        "profile:read",
        "profile:write",
        "request:comment",
        "user:read",
        "vendor:read",
        "billing:read",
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
        "notification:read",
        "profile:read",
        "profile:write",
        "request:comment",
        "user:read",
        "vendor:read",
        "billing:read",
    },
    "vendor": {
        "investigation:read",
        "approval:read",
        "knowledge:read",
        "notification:read",
        "profile:read",
        "profile:write",
        "request:comment",
        "vendor:read",
    },
    "admin": set(_ALL_PERMISSIONS),
}

# Risk levels a role may approve.  High-risk actions always require approver/admin.
RISK_APPROVAL_MATRIX: dict[str, set[str]] = {
    "low": {"approver", "admin", "responder"},
    "medium": {"approver", "admin", "responder"},
    "high": {"approver", "admin"},
    "critical": {"admin"},
}


def normalize_role(role: str | None) -> str:
    role = (role or "").strip().lower()
    return LEGACY_ROLE_ALIASES.get(role, role)


def permissions_for(role: str) -> set[str]:
    return ROLE_PERMISSIONS.get(normalize_role(role), set())


def has_permission(role: str, permission: str) -> bool:
    return permission in permissions_for(role)


def can_approve(role: str, risk: str) -> bool:
    return normalize_role(role) in RISK_APPROVAL_MATRIX.get(risk, {"admin"})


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


def validate_password_strength(password: str) -> None:
    """Raise HTTP 422 for weak passwords (registration and password change)."""
    problems = []
    if len(password) < 10:
        problems.append("at least 10 characters")
    if not any(c.isupper() for c in password):
        problems.append("an uppercase letter")
    if not any(c.islower() for c in password):
        problems.append("a lowercase letter")
    if not any(c.isdigit() for c in password):
        problems.append("a digit")
    if problems:
        raise HTTPException(
            status_code=422,
            detail="Password must contain " + ", ".join(problems) + ".",
        )


# --------------------------------------------------------------------------- #
# JWT & server-side sessions
# --------------------------------------------------------------------------- #
def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def create_access_token(
    user: User, *, session_jti: str | None = None, expires_at: datetime | None = None
) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    expires = expires_at or now + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": user.id,
        "email": user.email,
        "name": user.name,
        "role": normalize_role(user.role),
        "org_id": user.org_id,
        "ver": user.token_version,
        "sid": session_jti,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": session_jti or base64.urlsafe_b64encode(os.urandom(12)).decode(),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)
    return token, int(expires.timestamp())


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])


def start_session(
    db: Session,
    user: User,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, int]:
    """Create a server-side session and its signed token."""
    jti = secrets.token_urlsafe(24)
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_ttl_minutes)
    row = UserSession(
        user_id=user.id,
        jti=jti,
        expires_at=expires,
        ip=ip,
        user_agent=(user_agent or "")[:255] or None,
        last_seen_at=datetime.now(timezone.utc),
    )
    db.add(row)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return create_access_token(user, session_jti=jti, expires_at=expires)


def revoke_session(db: Session, user: User, jti: str | None) -> bool:
    if not jti:
        return False
    row = db.scalar(select(UserSession).where(UserSession.jti == jti, UserSession.user_id == user.id))
    if row is None or row.revoked_at is not None:
        return False
    row.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return True


def revoke_all_sessions(db: Session, user: User, *, keep_jti: str | None = None) -> int:
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user.id)).all()
    count = 0
    now = datetime.now(timezone.utc)
    for row in rows:
        if row.revoked_at is None and row.jti != keep_jti:
            row.revoked_at = now
            count += 1
    user.token_version = int(user.token_version or 0) + 1
    db.commit()
    return count


@dataclass
class AuthContext:
    user: User
    token: str
    claims: dict
    session: UserSession | None = None

    @property
    def jti(self) -> str | None:
        return self.claims.get("sid")


# --------------------------------------------------------------------------- #
# FastAPI dependencies
# --------------------------------------------------------------------------- #
def get_current_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthContext:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials
    try:
        payload = decode_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired, please sign in again")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid authentication token")

    user = db.get(User, payload.get("sub"))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User no longer active")

    if int(payload.get("ver", 0)) != int(user.token_version or 0):
        raise HTTPException(status_code=401, detail="Session revoked, please sign in again")

    session = None
    if payload.get("sid"):
        session = db.scalar(
            select(UserSession).where(
                UserSession.jti == payload["sid"], UserSession.user_id == user.id
            )
        )
        if session is None:
            raise HTTPException(status_code=401, detail="Session not recognised")
        if session.revoked_at is not None:
            raise HTTPException(status_code=401, detail="Session revoked, please sign in again")
        if _aware(session.expires_at) and _aware(session.expires_at) <= datetime.now(timezone.utc):
            raise HTTPException(status_code=401, detail="Session expired, please sign in again")

    return AuthContext(user=user, token=token, claims=payload, session=session)


def get_current_user(ctx: AuthContext = Depends(get_current_context)) -> User:
    return ctx.user


def require(permission: str):
    """Dependency factory enforcing a named permission."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{normalize_role(user.role)}' lacks permission '{permission}'",
            )
        return user

    return dependency


def require_role(*roles: str):
    allowed = {normalize_role(r) for r in roles}

    def dependency(user: User = Depends(get_current_user)) -> User:
        if normalize_role(user.role) not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{normalize_role(user.role)}' cannot access this resource",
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
