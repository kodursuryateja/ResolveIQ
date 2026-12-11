"""Startup data repairs for issues that cannot be fixed by schema migration alone.

Repairs are idempotent: once the rows are corrected nothing matches again.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import or_, select

from .db import session_scope
from .models import Approval, Investigation
from .services.events import emit

logger = logging.getLogger("resolveiq.repair")

TERMINAL = {"completed", "partially_completed", "failed", "rejected", "cancelled"}


def repair_shared_checkpoint_threads() -> int:
    """Give every investigation its own LangGraph thread id.

    An earlier build set ``thread_id = f"inv-{inv.id}"`` *before* the database
    generated the id, so every row became ``inv-None`` and LangGraph reused one
    checkpoint across unrelated investigations. Completed rows only need the id
    corrected. A non-terminal row cannot be resumed safely because its checkpoint
    state belongs to another investigation, so it is failed with an explanation
    and any pending approval is invalidated instead of being silently executed.
    """
    repaired = 0
    with session_scope() as db:
        rows = db.scalars(
            select(Investigation).where(
                or_(
                    Investigation.thread_id.is_(None),
                    Investigation.thread_id.like("inv-None%"),
                )
            )
        ).all()
        if not rows:
            return 0

        for inv in rows:
            previous = inv.thread_id
            inv.thread_id = f"inv-{inv.id}"
            repaired += 1
            if inv.status in TERMINAL:
                continue

            inv.status = "failed"
            inv.resolution_status = "unresolved"
            inv.completed_at = datetime.now(timezone.utc)
            inv.error = {
                "message": (
                    "This request used a checkpoint shared with other investigations, "
                    "so its workflow state could not be trusted. Submit a new request."
                ),
                "stage": "checkpoint-repair",
                "at": datetime.now(timezone.utc).isoformat(),
            }
            for approval in db.scalars(
                select(Approval).where(
                    Approval.investigation_id == inv.id, Approval.status == "pending"
                )
            ).all():
                approval.status = "invalidated"
            emit(
                db,
                inv.id,
                type="workflow_error",
                title="Investigation invalidated by checkpoint repair",
                detail=(
                    f"thread_id {previous!r} was shared between investigations. "
                    "Pending approvals were invalidated; submit a new request."
                ),
                level="error",
                agent="runtime",
            )
        db.commit()

    logger.warning("repaired %s investigation thread ids", repaired)
    return repaired
