"""In-app notification centre (no email or SMS is ever sent)."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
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


@router.get("/stream")
def stream_notifications(
    request: Request,
    user: User = Depends(require("notification:read")),
):
    """Server-Sent Events stream of this user's new notifications.

    Only persisted rows for the authenticated account are emitted; the stream
    never carries another user's or another organisation's data. Clients may
    reconnect safely: they simply refetch the authoritative inbox.
    """
    user_id = user.id

    async def event_generator():
        from ..db import SessionLocal

        since = datetime.now(timezone.utc).replace(tzinfo=None)
        seen: set[str] = set()
        last_unread: int | None = None
        idle = 0
        try:
            while True:
                if await request.is_disconnected():
                    break
                with SessionLocal() as session:
                    rows = session.scalars(
                        select(Notification)
                        .where(
                            Notification.user_id == user_id,
                            Notification.created_at >= since,
                        )
                        .order_by(Notification.created_at)
                        .limit(50)
                    ).all()
                    unread = session.scalar(
                        select(func.count(Notification.id)).where(
                            Notification.user_id == user_id,
                            Notification.read_at.is_(None),
                        )
                    ) or 0
                    payloads = [
                        NotificationOut.model_validate(row).model_dump(mode="json")
                        for row in rows
                        if row.id not in seen
                    ]
                for payload in payloads:
                    seen.add(payload["id"])
                    idle = 0
                    yield (
                        "event: notification\n"
                        f"data: {json.dumps(payload, default=str)}\n\n"
                    )
                if unread != last_unread:
                    last_unread = int(unread)
                    yield f"event: unread\ndata: {json.dumps({'unread': int(unread)})}\n\n"
                idle += 1
                if idle % 15 == 0:
                    yield ": keep-alive\n\n"
                await asyncio.sleep(2)
        except asyncio.CancelledError:  # client disconnected
            return

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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
