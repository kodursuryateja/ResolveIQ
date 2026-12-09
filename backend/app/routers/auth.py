"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas import LoginRequest, TokenResponse, UserOut
from ..security import (
    create_access_token,
    get_current_user,
    permissions_for,
    rate_limiter,
    verify_password,
)
from ..seed import demo_credentials
from ..services.audit import audit

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    if not rate_limiter.allow(f"login:{client_ip}"):
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again shortly.")

    user = db.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        audit(
            db, actor=payload.email, actor_role="anonymous", action="auth.login",
            outcome="denied", detail="Invalid credentials", ip=client_ip, resource_type="user",
        )
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token, expires_at = create_access_token(user)
    audit(
        db, actor=user.email, actor_role=user.role, action="auth.login", outcome="ok",
        resource_type="user", resource_id=user.id, ip=client_ip,
    )
    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserOut.model_validate(user),
        permissions=sorted(permissions_for(user.role)),
    )


@router.get("/me", response_model=TokenResponse)
def me(user: User = Depends(get_current_user)):
    token, expires_at = create_access_token(user)
    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserOut.model_validate(user),
        permissions=sorted(permissions_for(user.role)),
    )


@router.get("/demo-accounts")
def demo_accounts():
    """Development-only convenience: demo logins for role testing.

    Returns an empty list in production and never exposes real credentials.
    """
    accounts = demo_credentials()
    return {"accounts": accounts, "enabled": bool(accounts)}
