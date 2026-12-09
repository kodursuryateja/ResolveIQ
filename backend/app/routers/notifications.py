"""In-app notification centre (no email or SMS is ever sent)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Notification, User
from ..schemas import NotificationOut, UnreadCount
from ..security import require
from ..services.audit import audit

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    user: User = Depends(require("notification:read")),
    db: Session = Depends(get_db),
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=200),
):
    stmt = (
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    return [NotificationOut.model_validate(n) for n in db.scalars(stmt).all()]


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(
    user: User = Depends(require("notification:read")),
    db: Session = Depends(get_db),
):
    count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == user.id, Notification.read_at.is_(None)
        )
    ) or 0
    return UnreadCount(unread=int(count))


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: str,
    user: User = Depends(require("notification:read")),
    db: Session = Depends(get_db),
):
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Notification not found")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
    return NotificationOut.model_validate(row)


@router.post("/read-all")
def mark_all_read(
    user: User = Depends(require("notification:read")),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Notification).where(
            Notification.user_id == user.id, Notification.read_at.is_(None)
        )
    ).all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.read_at = now
    db.commit()
    return {"message": f"Marked {len(rows)} notifications as read"}


@router.delete("/{notification_id}")
def delete_notification(
    notification_id: str,
    user: User = Depends(require("notification:read")),
    db: Session = Depends(get_db),
):
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Notification not found")
    db.delete(row)
    db.commit()
    audit(
        db, actor=user.email, actor_role=user.role, action="notification.delete",
        resource_type="notification", resource_id=notification_id, org_id=user.org_id,
    )
    return {"message": "Notification deleted"}
