"""Health, readiness, settings and tool registry introspection."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..agents.workflow import active_count, capacity, peak_active_count
from ..config import settings
from ..db import get_db
from ..knowledge.service import stats as knowledge_stats
from ..models import Investigation, User
from ..schemas import HealthResponse, ReadinessResponse, SettingsOut
from ..security import RISK_APPROVAL_MATRIX, ROLE_PERMISSIONS, ROLES, require
from ..seed import demo_credentials
from ..tools import registry

VERSION = "5.0.0"
router = APIRouter(tags=["System"])
_STARTED_AT = time.monotonic()


@router.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)):
    db_ok = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        db_ok = f"error: {str(exc)[:120]}"
    try:
        kb_backend = knowledge_stats(db)["backend"]
    except Exception:  # noqa: BLE001
        kb_backend = "unavailable"
    return HealthResponse(
        status="ok" if db_ok == "ok" else "degraded",
        version=VERSION,
        database=db_ok,
        llm_configured=settings.llm_configured,
        knowledge_backend=kb_backend,
        active_workflows=active_count(),
        max_concurrent_workflows=capacity(),
    )


@router.get("/ready", response_model=ReadinessResponse)
def ready(db: Session = Depends(get_db)):
    checks = {}
    ok = True
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {str(exc)[:80]}"
        ok = False
    try:
        s = knowledge_stats(db)
        checks["knowledge_index"] = "ok" if s["documents"] > 0 else "empty"
        if s["documents"] == 0:
            ok = False
    except Exception as exc:  # noqa: BLE001
        checks["knowledge_index"] = f"error: {str(exc)[:80]}"
        ok = False
    checks["llm"] = "configured" if settings.llm_configured else "not_configured (deterministic fallback)"
    checks["tools"] = f"{len(registry.names())} registered"
    return ReadinessResponse(ready=ok, checks=checks)


@router.get("/settings", response_model=SettingsOut)
def get_settings_view(
    db: Session = Depends(get_db),
    user: User = Depends(require("settings:read")),
):
    return SettingsOut(
        environment=settings.environment,
        llm_model=settings.llm_model,
        llm_configured=settings.llm_configured,
        llm_fallback_model=settings.llm_fallback_model,
        embedding_model=settings.llm_embedding_model,
        max_workflow_steps=settings.max_workflow_steps,
        max_replans=settings.max_replans,
        llm_max_calls_per_investigation=settings.llm_max_calls_per_investigation,
        llm_token_budget_per_investigation=settings.llm_token_budget_per_investigation,
        tool_timeout_seconds=settings.tool_timeout_seconds,
        retrieval_top_k=settings.retrieval_top_k,
        allowlisted_hosts=settings.allowed_hosts,
        github_repo=settings.github_repo or None,
        github_configured=settings.github_configured,
        live_network_enabled=settings.enable_live_network,
        demo_users_enabled=bool(demo_credentials()),
        roles=list(ROLES),
        role_permissions={role: sorted(perms) for role, perms in ROLE_PERMISSIONS.items()},
        risk_matrix={risk: sorted(roles) for risk, roles in RISK_APPROVAL_MATRIX.items()},
        version=VERSION,
    )


@router.get("/tools")
def list_tools(user: User = Depends(require("settings:read"))):
    """Public-safe view of the allowlisted tool registry (no credentials)."""
    return {"tools": registry.describe()}


@router.get("/metrics")
def metrics(
    db: Session = Depends(get_db),
    user: User = Depends(require("settings:read")),
):
    """Tenant-scoped operational metrics for dashboards and health checks.

    Values come from persisted rows and the live worker pool, never from
    estimates.  Access is permission-checked and the investigation counts are
    scoped with the same access helper as every other endpoint, so an operator
    in one organisation cannot observe another organisation's volume.
    """
    from ..services.access import investigation_query_for

    base = investigation_query_for(user).subquery()
    total = int(db.scalar(select(func.count()).select_from(base)) or 0)
    by_status = {
        status: int(count)
        for status, count in db.execute(
            select(base.c.status, func.count()).group_by(base.c.status)
        ).all()
    }
    terminal = sum(
        by_status.get(status, 0)
        for status in ("completed", "partially_completed", "rejected", "failed", "cancelled")
    )
    verified = int(
        db.scalar(
            select(func.count())
            .select_from(base)
            .where(base.c.resolution_status == "resolved_verified")
        )
        or 0
    )
    latency = db.scalar(select(func.avg(base.c.latency_ms)).where(base.c.latency_ms.isnot(None)))
    kb = knowledge_stats(db)
    return {
        "version": VERSION,
        "environment": settings.environment,
        "uptime_seconds": int(time.monotonic() - _STARTED_AT),
        "workflows": {
            "active": active_count(),
            "peak_since_start": peak_active_count(),
            "capacity": capacity(),
        },
        "investigations": {
            "total": total,
            "terminal": terminal,
            "verified_resolutions": verified,
            "verified_resolution_rate": round(verified / terminal, 4) if terminal else None,
            "mean_latency_ms": int(latency) if latency else None,
            "by_status": by_status,
        },
        "knowledge": kb,
        "llm": {
            "configured": settings.llm_configured,
            "model": settings.llm_model,
            "fallback_model": settings.llm_fallback_model,
        },
    }


@router.get("/stats/overview")
def overview(
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    from ..services.access import investigation_query_for

    base = investigation_query_for(user).subquery()
    total = db.scalar(select(func.count()).select_from(base)) or 0
    by_status = {}
    for status, count in db.execute(
        select(base.c.status, func.count()).group_by(base.c.status)
    ).all():
        by_status[status] = int(count)
    by_severity = {}
    for severity, count in db.execute(
        select(base.c.severity, func.count()).group_by(base.c.severity)
    ).all():
        by_severity[severity] = int(count)
    by_lifecycle = {}
    for lifecycle, count in db.execute(
        select(base.c.lifecycle_status, func.count()).group_by(base.c.lifecycle_status)
    ).all():
        by_lifecycle[lifecycle] = int(count)
    by_priority = {}
    for priority, count in db.execute(
        select(base.c.priority, func.count()).group_by(base.c.priority)
    ).all():
        by_priority[priority] = int(count)
    verified = db.scalar(
        select(func.count()).select_from(base).where(base.c.resolution_status == "resolved_verified")
    ) or 0
    completed = db.scalar(
        select(func.count()).select_from(base).where(
            base.c.status.in_(["completed", "partially_completed", "rejected", "failed"])
        )
    ) or 0
    latency = db.scalar(
        select(func.avg(base.c.latency_ms)).where(base.c.latency_ms.isnot(None))
    )
    unassigned = db.scalar(
        select(func.count()).select_from(base).where(base.c.assigned_to.is_(None))
    ) or 0
    assigned_to_me = db.scalar(
        select(func.count()).select_from(base).where(base.c.assigned_to == user.id)
    ) or 0
    awaiting_customer = db.scalar(
        select(func.count()).select_from(base).where(base.c.lifecycle_status == "awaiting_customer")
    ) or 0
    return {
        "total": int(total),
        "by_status": by_status,
        "by_severity": by_severity,
        "by_lifecycle": by_lifecycle,
        "by_priority": by_priority,
        "unassigned": int(unassigned),
        "assigned_to_me": int(assigned_to_me),
        "awaiting_customer": int(awaiting_customer),
        "verified_resolutions": int(verified),
        "verified_resolution_rate": round(verified / completed, 4) if completed else None,
        "mean_latency_ms": int(latency) if latency else None,
        "active_workflows": active_count(),
    }
