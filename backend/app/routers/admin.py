"""Organisation administration: users, privileged role assignment and vendors.

Every endpoint is scoped to the administrator's own organisation.  A public
registration can never reach these endpoints, and only an administrator may
assign a privileged role.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Organization, User, Vendor
from ..schemas import (
    AdminOrganizationOut,
    AdminUserCreate,
    AdminUserUpdate,
    OrganizationOut,
    RoleDecision,
    UserOut,
    VendorCreate,
    VendorOut,
)
from ..security import (
    ROLES,
    hash_password,
    normalize_role,
    require,
    validate_password_strength,
)
from ..services.audit import audit
from ..services.job_titles import catalog as job_title_catalog, default_title, resolve_job_title
from .auth import user_out

router = APIRouter(prefix="/admin", tags=["Administration"])


def _org_user(db: Session, admin: User, user_id: str) -> User:
    row = db.get(User, user_id)
    if row is None or row.org_id != admin.org_id:
        raise HTTPException(status_code=404, detail="User not found")
    return row


def _resolve_title(job_title_id: str | None, custom_job_title: str | None, role: str):
    """Return the catalogue title for an administrator change.

    Missing selections fall back to the title that matches the assigned role;
    arbitrary free text is never accepted as a title.
    """
    if job_title_id:
        return resolve_job_title(job_title_id, custom_job_title)
    fallback = default_title(role)
    return fallback, fallback.title


@router.get("/organization", response_model=AdminOrganizationOut)
def get_organization(
    user: User = Depends(require("org:manage")),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, user.org_id) if user.org_id else None
    if org is None:
        raise HTTPException(status_code=404, detail="Organisation not found")
    return AdminOrganizationOut.model_validate(org)


@router.get("/users", response_model=list[UserOut])
def list_users(
    user: User = Depends(require("user:read")),
    db: Session = Depends(get_db),
    role: str | None = None,
    q: str | None = None,
    limit: int = Query(200, ge=1, le=500),
):
    stmt = select(User).where(User.org_id == user.org_id).order_by(User.name)
    if role:
        stmt = stmt.where(User.role == normalize_role(role))
    if q:
        needle = f"%{q.strip()[:100]}%"
        stmt = stmt.where((User.name.ilike(needle)) | (User.email.ilike(needle)))
    rows = db.scalars(stmt.limit(limit)).all()
    return [user_out(db, row) for row in rows]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    payload: AdminUserCreate,
    request: Request,
    admin: User = Depends(require("user:manage")),
    db: Session = Depends(get_db),
):
    if not admin.org_id:
        raise HTTPException(status_code=403, detail="Administrator is not attached to an organisation")
    validate_password_strength(payload.password)
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    role = normalize_role(payload.role)
    if role not in ROLES:
        raise HTTPException(status_code=422, detail="Unknown role")
    vendor_id = None
    if role == "vendor":
        vendor = db.get(Vendor, payload.vendor_id) if payload.vendor_id else None
        if vendor is None or vendor.org_id != admin.org_id:
            raise HTTPException(status_code=422, detail="A valid vendor for this organisation is required")
        vendor_id = vendor.id
    item, display_title = _resolve_title(payload.job_title_id, payload.custom_job_title, role)
    user = User(
        email=email,
        name=payload.name.strip(),
        role=role,
        title=display_title,
        job_title_id=item.id,
        requested_role=role,
        role_status="approved",
        verification_status="verified",
        org_id=admin.org_id,
        vendor_id=vendor_id,
        password_hash=hash_password(payload.password),
        is_demo=False,
        must_change_password=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    audit(
        db, actor=admin.email, actor_role=admin.role, action="admin.user_create",
        resource_type="user", resource_id=user.id, org_id=admin.org_id,
        detail=f"role={role}", ip=request.client.host if request.client else None,
    )
    return user_out(db, user)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    payload: AdminUserUpdate,
    request: Request,
    admin: User = Depends(require("user:manage")),
    db: Session = Depends(get_db),
):
    target = _org_user(db, admin, user_id)
    changed: list[str] = []
    if payload.name is not None:
        target.name = payload.name.strip()
        changed.append("name")
    if payload.job_title_id is not None:
        item, display_title = _resolve_title(
            payload.job_title_id, payload.custom_job_title, payload.role or target.role
        )
        target.title = display_title
        target.job_title_id = item.id
        changed.append(f"job_title={item.id}")
    elif payload.title is not None:
        # Legacy free-text titles are matched to the catalogue; arbitrary text is
        # rejected so the catalogue remains the single source of truth.
        match = next(
            (item for item in job_title_catalog()["titles"]
             if item["title"].lower() == payload.title.strip().lower()),
            None,
        )
        if match is None:
            raise HTTPException(status_code=422, detail="Select a job title from the catalogue.")
        target.title = match["title"]
        target.job_title_id = match["id"]
        changed.append("title")
    if payload.is_active is not None:
        if target.id == admin.id and not payload.is_active:
            raise HTTPException(status_code=422, detail="You cannot deactivate your own account")
        target.is_active = payload.is_active
        changed.append(f"active={payload.is_active}")
    if payload.role is not None:
        role = normalize_role(payload.role)
        if role not in ROLES:
            raise HTTPException(status_code=422, detail="Unknown role")
        if target.id == admin.id and role != "admin":
            raise HTTPException(status_code=422, detail="You cannot remove your own administrator role")
        target.role = role
        target.requested_role = role
        target.role_status = "approved"
        target.verification_status = "verified"
        changed.append(f"role={role}")
        if role == "vendor":
            vendor = db.get(Vendor, payload.vendor_id or target.vendor_id or "")
            if vendor is None or vendor.org_id != admin.org_id:
                raise HTTPException(status_code=422, detail="A valid vendor for this organisation is required")
            target.vendor_id = vendor.id
        else:
            target.vendor_id = None
    target.token_version = int(target.token_version or 0) + 1  # force re-authentication
    db.commit()
    db.refresh(target)
    audit(
        db, actor=admin.email, actor_role=admin.role, action="admin.user_update",
        resource_type="user", resource_id=target.id, org_id=admin.org_id,
        detail=", ".join(changed) or "no changes",
        ip=request.client.host if request.client else None,
    )
    return user_out(db, target)


@router.delete("/users/{user_id}", response_model=UserOut)
def deactivate_user(
    user_id: str,
    request: Request,
    admin: User = Depends(require("user:manage")),
    db: Session = Depends(get_db),
):
    target = _org_user(db, admin, user_id)
    if target.id == admin.id:
        raise HTTPException(status_code=422, detail="You cannot deactivate your own account")
    target.is_active = False
    target.token_version = int(target.token_version or 0) + 1
    db.commit()
    audit(
        db, actor=admin.email, actor_role=admin.role, action="admin.user_deactivate",
        resource_type="user", resource_id=target.id, org_id=admin.org_id,
        ip=request.client.host if request.client else None,
    )
    return user_out(db, target)


@router.get("/role-requests", response_model=list[UserOut])
def list_role_requests(
    user: User = Depends(require("user:manage")),
    db: Session = Depends(get_db),
    status: str = Query("pending"),
):
    """Accounts whose job title requests a role their assigned role does not grant."""
    if status not in {"pending", "approved", "rejected", "all"}:
        raise HTTPException(status_code=422, detail="Unknown role-request status")
    stmt = select(User).where(User.org_id == user.org_id)
    if status != "all":
        stmt = stmt.where(User.role_status == status)
    rows = db.scalars(stmt.order_by(User.created_at)).all()
    return [user_out(db, row) for row in rows]


@router.post("/role-requests/{user_id}/decision", response_model=UserOut)
def decide_role_request(
    user_id: str,
    payload: RoleDecision,
    request: Request,
    admin: User = Depends(require("user:manage")),
    db: Session = Depends(get_db),
):
    """Approve or reject a requested role.  The API decides, never the client."""
    target = _org_user(db, admin, user_id)
    if target.role_status != "pending":
        raise HTTPException(status_code=409, detail="This role request is no longer pending")
    changed = f"decision={payload.decision}; requested={target.requested_role}"
    if payload.decision == "approve":
        role = normalize_role(payload.role or target.requested_role or "customer")
        if role not in ROLES:
            raise HTTPException(status_code=422, detail="Unknown role")
        if role == "vendor":
            vendor = db.get(Vendor, payload.vendor_id or target.vendor_id or "")
            if vendor is None or vendor.org_id != admin.org_id:
                raise HTTPException(
                    status_code=422, detail="A valid vendor for this organisation is required"
                )
            target.vendor_id = vendor.id
        else:
            target.vendor_id = None
        target.role = role
        target.requested_role = role
        target.role_status = "approved"
        target.verification_status = "verified"
        changed += f"; assigned={role}"
    else:
        target.role_status = "rejected"
        target.verification_status = "rejected"
        changed += "; assigned=unchanged"
    target.token_version = int(target.token_version or 0) + 1
    db.commit()
    db.refresh(target)
    audit(
        db, actor=admin.email, actor_role=admin.role, action="admin.role_request_decision",
        resource_type="user", resource_id=target.id, org_id=admin.org_id,
        detail=changed + (f"; note={payload.note}" if payload.note else ""),
        ip=request.client.host if request.client else None,
    )
    return user_out(db, target)


@router.get("/vendors", response_model=list[VendorOut])
def list_vendors(
    user: User = Depends(require("vendor:read")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(Vendor).where(Vendor.org_id == user.org_id).order_by(Vendor.name)).all()
    return [VendorOut.model_validate(v) for v in rows]


@router.post("/vendors", response_model=VendorOut, status_code=201)
def create_vendor(
    payload: VendorCreate,
    request: Request,
    admin: User = Depends(require("vendor:manage")),
    db: Session = Depends(get_db),
):
    vendor = Vendor(
        org_id=admin.org_id,
        name=payload.name.strip(),
        service_category=payload.service_category.strip() or "infrastructure",
        contact_email=payload.contact_email,
        is_demo=False,
    )
    db.add(vendor)
    db.commit()
    db.refresh(vendor)
    audit(
        db, actor=admin.email, actor_role=admin.role, action="admin.vendor_create",
        resource_type="vendor", resource_id=vendor.id, org_id=admin.org_id,
        ip=request.client.host if request.client else None,
    )
    return VendorOut.model_validate(vendor)
