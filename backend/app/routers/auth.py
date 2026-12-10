"""Authentication, registration, profile and session endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, Organization, User, UserSession
from ..schemas import (
    LoginRequest,
    PasswordChange,
    ProfileUpdate,
    RegisterRequest,
    SessionOut,
    TokenResponse,
    UserOut,
)
from ..security import (
    AuthContext,
    SELF_REGISTER_ROLE,
    get_current_context,
    get_current_user,
    hash_password,
    permissions_for,
    rate_limiter,
    require,
    revoke_all_sessions,
    revoke_session,
    start_session,
    validate_password_strength,
    verify_password,
)
from ..seed import demo_credentials
from ..services.audit import audit
from ..services.job_titles import catalog as job_title_catalog, resolve_job_title

router = APIRouter(prefix="/auth", tags=["Authentication"])


def user_out(db: Session, user: User) -> UserOut:
    data = UserOut.model_validate(user).model_dump()
    org = db.get(Organization, user.org_id) if user.org_id else None
    data["org_name"] = org.name if org else None
    data["org_id"] = user.org_id
    return UserOut(**data)


def _session_payload(db: Session, user: User, token: str, expires_at: int) -> TokenResponse:
    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=user_out(db, user),
        permissions=sorted(permissions_for(user.role)),
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = _client_ip(request)
    if not rate_limiter.allow(f"login:{client_ip}"):
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again shortly.")

    user = db.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        audit(
            db, actor=payload.email, actor_role="anonymous", action="auth.login",
            outcome="denied", detail="Invalid credentials", ip=client_ip, resource_type="user",
        )
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token, expires_at = start_session(
        db, user, ip=client_ip, user_agent=request.headers.get("user-agent")
    )
    audit(
        db, actor=user.email, actor_role=user.role, action="auth.login", outcome="ok",
        resource_type="user", resource_id=user.id, ip=client_ip, org_id=user.org_id,
    )
    return _session_payload(db, user, token, expires_at)


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Public self-registration.  Always creates a *customer* account.

    An organisation registration code is required; privileged roles can only be
    assigned afterwards by an administrator of that organisation.
    """
    client_ip = _client_ip(request)
    if not rate_limiter.allow(f"register:{client_ip}"):
        raise HTTPException(status_code=429, detail="Too many registration attempts.")
    validate_password_strength(payload.password)
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    org = db.scalar(
        select(Organization).where(
            Organization.registration_code == payload.organization_code.strip().upper()
        )
    )
    if org is None or org.status != "active":
        raise HTTPException(status_code=404, detail="Organisation registration code is not valid")

    title_id = payload.job_title_id
    custom_title = payload.custom_job_title
    if not title_id and payload.title:
        # Legacy free-text registrations are matched to the catalogue; arbitrary
        # free text is not accepted as a job title.
        match = next(
            (item for item in job_title_catalog()["titles"]
             if item["title"].lower() == payload.title.strip().lower()),
            None,
        )
        if match is None:
            raise HTTPException(status_code=422, detail="Select a job title from the catalogue.")
        title_id = match["id"]
    item, display_title = resolve_job_title(title_id or "business_user", custom_title)
    requested_role = item.requested_role
    user = User(
        email=email,
        name=payload.name.strip(),
        role=SELF_REGISTER_ROLE,
        title=display_title,
        job_title_id=item.id,
        requested_role=requested_role,
        role_status="approved" if requested_role == SELF_REGISTER_ROLE else "pending",
        verification_status="verified" if requested_role == SELF_REGISTER_ROLE else "pending",
        org_id=org.id,
        password_hash=hash_password(payload.password),
        is_demo=False,
        timezone="UTC",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token, expires_at = start_session(
        db, user, ip=client_ip, user_agent=request.headers.get("user-agent")
    )
    audit(
        db, actor=user.email, actor_role=user.role, action="auth.register", outcome="ok",
        resource_type="user", resource_id=user.id, ip=client_ip, org_id=org.id,
        detail=f"Self-registered into {org.name} as customer",
    )
    return _session_payload(db, user, token, expires_at)


@router.get("/me", response_model=TokenResponse)
def me(
    ctx: AuthContext = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    """Return the current session without silently rotating the token."""
    expires_at = int(ctx.claims.get("exp", 0))
    return _session_payload(db, ctx.user, ctx.token, expires_at)


@router.post("/logout")
def logout(
    ctx: AuthContext = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    revoked = revoke_session(db, ctx.user, ctx.jti)
    audit(
        db, actor=ctx.user.email, actor_role=ctx.user.role, action="auth.logout",
        resource_type="session", resource_id=ctx.jti, org_id=ctx.user.org_id,
    )
    return {"message": "Signed out", "revoked": revoked}


@router.get("/demo-accounts")
def demo_accounts():
    """Demonstration convenience: demo logins and tenant join codes.

    Returns an empty list whenever ``SEED_DEMO_USERS`` is disabled, which is the
    required posture for any deployment handling real data.
    """
    accounts = demo_credentials()
    if not accounts:
        return {"accounts": [], "enabled": False, "organizations": []}
    from ..seed import DEMO_ORGS

    return {
        "accounts": accounts,
        "enabled": True,
        "organizations": [
            {"id": org_id, "name": name, "registration_code": code}
            for org_id, name, _slug, code, _plan in DEMO_ORGS
        ],
        "notice": "Demonstration accounts only. Do not reuse these credentials in production.",
    }


# --------------------------------------------------------------------------- #
# Profile & self-service
# --------------------------------------------------------------------------- #
@router.get("/job-titles")
def job_titles():
    """Public catalogue. The API still owns the title → requested-role mapping."""
    return job_title_catalog()


@router.get("/profile", response_model=UserOut)
def get_profile(
    user: User = Depends(require("profile:read")),
    db: Session = Depends(get_db),
):
    return user_out(db, user)


@router.patch("/profile", response_model=UserOut)
def update_profile(
    payload: ProfileUpdate,
    request: Request,
    user: User = Depends(require("profile:write")),
    db: Session = Depends(get_db),
):
    audit_note = ""
    title_id = payload.job_title_id
    if not title_id and payload.title is not None:
        match = next(
            (item for item in job_title_catalog()["titles"]
             if item["title"].lower() == payload.title.strip().lower()),
            None,
        )
        if match is None:
            raise HTTPException(status_code=422, detail="Select a job title from the catalogue.")
        title_id = match["id"]
    if title_id:
        item, display_title = resolve_job_title(title_id, payload.custom_job_title)
        user.title = display_title
        user.job_title_id = item.id
        if item.requested_role == user.role:
            user.requested_role = item.requested_role
            user.role_status = "approved"
            user.verification_status = "verified"
        else:
            # A title change may request a role, but it never grants one.
            user.requested_role = item.requested_role
            user.role_status = "pending"
            user.verification_status = "pending"
        audit_note = f"job_title={item.id}; requested_role={item.requested_role}"
    for field in ("name", "phone", "timezone"):
        value = getattr(payload, field)
        if value is not None:
            setattr(user, field, value.strip() or None)
    db.commit()
    db.refresh(user)
    audit(
        db, actor=user.email, actor_role=user.role, action="profile.update",
        resource_type="user", resource_id=user.id, org_id=user.org_id,
        ip=_client_ip(request), detail=audit_note or "profile fields updated",
    )
    return user_out(db, user)


@router.post("/password", response_model=dict)
def change_password(
    payload: PasswordChange,
    request: Request,
    ctx: AuthContext = Depends(get_current_context),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, ctx.user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    validate_password_strength(payload.new_password)
    ctx.user.password_hash = hash_password(payload.new_password)
    ctx.user.must_change_password = False
    revoked = revoke_all_sessions(db, ctx.user, keep_jti=None)
    audit(
        db, actor=ctx.user.email, actor_role=ctx.user.role, action="profile.password_change",
        resource_type="user", resource_id=ctx.user.id, org_id=ctx.user.org_id,
        ip=_client_ip(request), detail=f"revoked_sessions={revoked}",
    )
    return {"message": "Password changed. All sessions were revoked; please sign in again."}


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(
    user: User = Depends(require("profile:read")),
    db: Session = Depends(get_db),
    limit: int = Query(20, ge=1, le=100),
):
    rows = db.scalars(
        select(UserSession)
        .where(UserSession.user_id == user.id)
        .order_by(UserSession.created_at.desc())
        .limit(limit)
    ).all()
    return [SessionOut.model_validate(r) for r in rows]


@router.delete("/sessions/{session_id}")
def revoke_own_session(
    session_id: str,
    user: User = Depends(require("profile:write")),
    db: Session = Depends(get_db),
):
    row = db.get(UserSession, session_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Session not found")
    if row.revoked_at is None:
        from datetime import datetime, timezone

        row.revoked_at = datetime.now(timezone.utc)
        db.commit()
    audit(
        db, actor=user.email, actor_role=user.role, action="session.revoke",
        resource_type="session", resource_id=session_id, org_id=user.org_id,
    )
    return {"message": "Session revoked"}


@router.get("/activity")
def my_activity(
    user: User = Depends(require("profile:read")),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
):
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.actor == user.email)
        .order_by(AuditLog.ts.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "ts": r.ts,
            "action": r.action,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "outcome": r.outcome,
            "detail": r.detail,
        }
        for r in rows
    ]
