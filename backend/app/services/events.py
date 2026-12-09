"""Workflow event log — the single source of truth for the live workspace.

Events are written by the agent runtime (a worker thread) and streamed to the
browser over SSE.  Events live in the database, so a page reload or a backend
restart never loses the timeline and the UI never has to invent progress.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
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
) -> None:
    if investigation.status == "cancelled" and status != "cancelled":
        # Cancellation is terminal: an in-flight node must not overwrite it.
        return
    investigation.status = status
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
