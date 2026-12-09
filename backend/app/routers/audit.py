"""Audit log access (read-only, redacted at write time)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, User
from ..schemas import AuditLogOut
from ..security import require

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get("", response_model=list[AuditLogOut])
def list_audit(
    db: Session = Depends(get_db),
    user: User = Depends(require("audit:read")),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    action: str | None = None,
    actor: str | None = None,
    outcome: str | None = None,
    q: str | None = None,
):
    stmt = select(AuditLog).where(AuditLog.org_id == user.org_id)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if actor:
        stmt = stmt.where(AuditLog.actor.ilike(f"%{actor}%"))
    if outcome:
        stmt = stmt.where(AuditLog.outcome == outcome)
    if q:
        needle = f"%{q[:120]}%"
        stmt = stmt.where(or_(AuditLog.detail.ilike(needle),
                              AuditLog.resource_id.ilike(needle),
                              AuditLog.action.ilike(needle)))
    rows = db.scalars(stmt.order_by(AuditLog.ts.desc()).offset(offset).limit(limit)).all()
    return [AuditLogOut.model_validate(r) for r in rows]


@router.get("/actions")
def audit_actions(
    db: Session = Depends(get_db),
    user: User = Depends(require("audit:read")),
):
    rows = db.scalars(
        select(AuditLog.action)
        .where(AuditLog.org_id == user.org_id)
        .distinct()
    ).all()
    return {"actions": sorted(set(rows))}
