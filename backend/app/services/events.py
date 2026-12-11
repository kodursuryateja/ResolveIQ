"""Workflow event log — the single source of truth for the live workspace.

Events are written by the agent runtime (a worker thread) and streamed to the
browser over SSE.  Events live in the database, so a page reload or a backend
restart never loses the timeline and the UI never has to invent progress.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..models import Investigation, WorkflowEvent
from .redact import redact, redact_text

logger = logging.getLogger("resolveiq.events")

TERMINAL_STATUSES = {
    "completed",
    "partially_completed",
    "failed",
    "cancelled",
    "rejected",
    "needs_clarification",
    "awaiting_clarification",
}


def next_seq(db: Session, investigation_id: str) -> int:
    current = db.scalar(
        select(func.max(WorkflowEvent.seq)).where(WorkflowEvent.investigation_id == investigation_id)
    )
    return int(current or 0) + 1


def emit(
    db: Session,
    investigation_id: str,
    *,
    type: str,
    title: str,
    agent: str | None = None,
    detail: str | None = None,
    level: str = "info",
    data: dict | None = None,
    commit: bool = True,
) -> WorkflowEvent:
    event = WorkflowEvent(
        investigation_id=investigation_id,
        seq=next_seq(db, investigation_id),
        ts=datetime.now(timezone.utc),
        type=type,
        agent=agent,
        title=redact_text(title)[:240],
        detail=redact_text(detail) if detail else None,
        level=level,
        data=redact(data or {}),
    )
    db.add(event)
    db.flush()
    if commit:
        db.commit()
    return event


def set_status(
    db: Session,
    investigation: Investigation,
    status: str,
    *,
    title: str | None = None,
    detail: str | None = None,
    level: str = "info",
    commit: bool = True,
) -> bool:
    """Persist a status unless an operator cancelled the request meanwhile.

    The update is conditional at the database level, so a cancellation committed
    by another session can never be overwritten by an in-flight graph node. The
    check-then-write version this replaces lost that race under load.
    """
    if not persist_status(db, investigation, status):
        return False
    emit(
        db,
        investigation.id,
        type="status",
        title=title or f"Workflow status: {status.replace('_', ' ')}",
        detail=detail,
        level=level,
        data={"status": status},
        commit=commit,
    )
    return True


def persist_status(db: Session, investigation: Investigation, status: str) -> bool:
    """Write ``status`` with a cancellation guard, without emitting an event."""
    now = datetime.now(timezone.utc)
    stmt = (
        update(Investigation)
        .where(Investigation.id == investigation.id)
        .values(status=status, updated_at=now)
    )
    if status != "cancelled":
        stmt = stmt.where(Investigation.status != "cancelled")
    result = db.execute(stmt)
    if not result.rowcount:
        # Another session cancelled the request; reflect that truthfully.
        db.refresh(investigation)
        return False
    investigation.status = status
    investigation.updated_at = now
    return True
