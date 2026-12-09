"""Audit trail writer."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from ..models import AuditLog
from .redact import redact, redact_text

logger = logging.getLogger("resolveiq.audit")


def audit(
    db: Session,
    *,
    actor: str,
    actor_role: str,
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    outcome: str = "ok",
    detail: str = "",
    ip: str | None = None,
    meta: dict | None = None,
    commit: bool = True,
) -> None:
    """Persist an immutable audit record (never raises into the caller path)."""
    try:
        row = AuditLog(
            actor=actor or "system",
            actor_role=actor_role or "system",
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            detail=redact_text(detail or "")[:2000],
            ip=ip,
            meta=redact(meta or {}),
        )
        db.add(row)
        if commit:
            db.commit()
    except Exception:  # pragma: no cover - audit must not break the request
        logger.exception("failed to write audit record action=%s", action)
        db.rollback()
