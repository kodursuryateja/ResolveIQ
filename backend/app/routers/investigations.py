"""Investigation endpoints: create, list, inspect, stream, cancel, resume."""

from __future__ import annotations

import asyncio
import json
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..agents.workflow import (
    active_count,
    cancel as cancel_workflow,
    is_running,
    resume_after_clarification,
    start_investigation,
)
from ..db import get_db
from ..models import Approval, ExecutionRecord, Investigation, User, WorkflowEvent
from ..schemas import (
    ApprovalOut,
    CancelResponse,
    ExecutionOut,
    InvestigationCreate,
    InvestigationDetail,
    InvestigationSummary,
    MessageResponse,
    PaginatedInvestigations,
    ResumeResponse,
    TimelineResponse,
    ToolInvocationOut,
    WorkflowEventOut,
)
from ..security import get_current_user, rate_limiter, require
from ..services.audit import audit
from ..services.events import TERMINAL_STATUSES

logger = logging.getLogger("resolveiq.investigations")

router = APIRouter(prefix="/investigations", tags=["Investigations"])


def _incident_key(db: Session) -> str:
    year = time.strftime("%Y")
    count = db.scalar(select(func.count(Investigation.id))) or 0
    return f"INC-{year}-{int(count) + 1:04d}"


def _pending_approval_id(db: Session, investigation_id: str) -> str | None:
    row = db.scalar(
        select(Approval).where(
            Approval.investigation_id == investigation_id, Approval.status == "pending"
        )
    )
    return row.id if row else None


def _to_detail(db: Session, inv: Investigation) -> InvestigationDetail:
    creator = db.get(User, inv.created_by) if inv.created_by else None
    payload = InvestigationSummary.model_validate(inv).model_dump()
    payload["created_by_name"] = creator.name if creator else "System"
    return InvestigationDetail(
        **payload,
        request=inv.request,
        business_context=inv.business_context,
        business_objective=inv.business_objective,
        interpretation=inv.interpretation or {},
        plan=inv.plan or [],
        hypotheses=inv.hypotheses or [],
        resolution=inv.resolution or {},
        claims=inv.claims or [],
        verification=inv.verification or {},
        report=inv.report or {},
        evaluation=inv.evaluation or {},
        error=inv.error,
        provided_services=inv.provided_services or [],
        pending_approval_id=_pending_approval_id(db, inv.id),
    )


@router.post("", response_model=InvestigationDetail, status_code=201)
def create_investigation(
    payload: InvestigationCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:create")),
):
    client_ip = request.client.host if request.client else None
    if not rate_limiter.allow(f"create:{user.id}"):
        raise HTTPException(status_code=429, detail="Investigation creation rate limit reached")

    inv = Investigation(
        incident_key=_incident_key(db),
        request=payload.request,
        business_context=payload.business_context,
        provided_services=payload.affected_services,
        created_by=user.id,
        status="created",
        thread_id=f"{payload.request[:0]}{time.time_ns()}",
        plan=[],
        knowledge=[],
        tool_evidence=[],
    )
    inv.thread_id = f"inv-{inv.id}"
    db.add(inv)
    db.commit()
    db.refresh(inv)

    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.create",
        resource_type="investigation", resource_id=inv.id, ip=client_ip,
        detail=f"{inv.incident_key} created",
    )
    start_investigation(inv.id)
    return _to_detail(db, inv)


@router.get("", response_model=PaginatedInvestigations)
def list_investigations(
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    severity: str | None = None,
    q: str | None = None,
):
    stmt = select(Investigation)
    if status:
        stmt = stmt.where(Investigation.status == status)
    if severity:
        stmt = stmt.where(Investigation.severity == severity)
    if q:
        needle = f"%{q.strip()[:120]}%"
        stmt = stmt.where(
            or_(
                Investigation.request.ilike(needle),
                Investigation.title.ilike(needle),
                Investigation.incident_key.ilike(needle),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Investigation.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = []
    for inv in rows:
        creator = db.get(User, inv.created_by) if inv.created_by else None
        summary = InvestigationSummary.model_validate(inv).model_dump()
        summary["created_by_name"] = creator.name if creator else "System"
        items.append(InvestigationSummary(**summary))
    return PaginatedInvestigations(items=items, total=int(total), page=page, page_size=page_size)


@router.get("/{investigation_id}", response_model=InvestigationDetail)
def get_investigation(
    investigation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return _to_detail(db, inv)


@router.get("/{investigation_id}/timeline", response_model=TimelineResponse)
def get_timeline(
    investigation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")

    events = db.scalars(
        select(WorkflowEvent)
        .where(WorkflowEvent.investigation_id == investigation_id)
        .order_by(WorkflowEvent.seq)
    ).all()
    from ..models import ToolInvocation

    invocations = db.scalars(
        select(ToolInvocation)
        .where(ToolInvocation.investigation_id == investigation_id)
        .order_by(ToolInvocation.created_at)
    ).all()
    approval = db.scalar(
        select(Approval)
        .where(Approval.investigation_id == investigation_id)
        .order_by(Approval.requested_at.desc())
    )
    execution = db.scalar(
        select(ExecutionRecord)
        .where(ExecutionRecord.investigation_id == investigation_id)
        .order_by(ExecutionRecord.created_at.desc())
    )

    approval_out = None
    if approval:
        approval_out = ApprovalOut.model_validate(approval)
        approval_out.incident_key = inv.incident_key
        approval_out.can_decide = (
            approval.status == "pending"
            and user.role in {"admin", "approver", "responder"}
        )

    return TimelineResponse(
        investigation=_to_detail(db, inv),
        events=[WorkflowEventOut.model_validate(e) for e in events],
        tool_invocations=[ToolInvocationOut.model_validate(t) for t in invocations],
        approval=approval_out,
        execution=ExecutionOut.model_validate(execution) if execution else None,
    )


@router.get("/{investigation_id}/events")
def stream_events(
    investigation_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
    since: int = Query(0, ge=0),
):
    """Server-Sent Events stream of persisted workflow events.

    The client authenticates with its normal bearer token (fetch-based SSE), so no
    credentials ever appear in a URL.
    """
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")

    async def event_generator():
        last_id = since
        idle = 0
        from ..db import SessionLocal

        try:
            while True:
                if await request.is_disconnected():
                    break
                with SessionLocal() as session:
                    rows = session.scalars(
                        select(WorkflowEvent)
                        .where(
                            WorkflowEvent.investigation_id == investigation_id,
                            WorkflowEvent.id > last_id,
                        )
                        .order_by(WorkflowEvent.id)
                        .limit(50)
                    ).all()
                    payloads = [
                        {
                            "id": row.id,
                            "seq": row.seq,
                            "ts": row.ts.isoformat() if row.ts else None,
                            "type": row.type,
                            "agent": row.agent,
                            "title": row.title,
                            "detail": row.detail,
                            "level": row.level,
                            "data": row.data or {},
                        }
                        for row in rows
                    ]
                    current = session.get(Investigation, investigation_id)
                    status = current.status if current else "unknown"
                    running = is_running(investigation_id)

                for payload in payloads:
                    last_id = max(last_id, int(payload["id"]))
                    idle = 0
                    yield f"id: {payload['id']}\nevent: workflow\ndata: {json.dumps(payload, default=str)}\n\n"

                if not payloads:
                    idle += 1
                    if idle % 20 == 0:
                        yield ": keep-alive\n\n"

                if status in TERMINAL_STATUSES and not running and not payloads:
                    yield f"event: done\ndata: {json.dumps({'status': status})}\n\n"
                    break
                await asyncio.sleep(0.5)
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


@router.post("/{investigation_id}/cancel", response_model=CancelResponse)
def cancel_investigation(
    investigation_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:cancel")),
):
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    status = cancel_workflow(investigation_id)
    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.cancel",
        resource_type="investigation", resource_id=investigation_id,
        ip=request.client.host if request.client else None,
        detail=f"status={status}",
    )
    return CancelResponse(id=investigation_id, status=status,
                          message="Investigation cancelled. No further actions will execute.")


@router.post("/{investigation_id}/clarify", response_model=ResumeResponse)
def clarify(
    investigation_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:resume")),
):
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    clarification = str(payload.get("clarification", "")).strip()
    if len(clarification) < 8:
        raise HTTPException(status_code=422, detail="Provide at least a sentence of clarification")
    try:
        resume_after_clarification(investigation_id, clarification[:1500])
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.clarify",
        resource_type="investigation", resource_id=investigation_id,
        detail=clarification[:300],
    )
    return ResumeResponse(id=investigation_id, status="resumed",
                          message="Clarification applied. Investigation resuming.")


@router.get("/{investigation_id}/report")
def download_report(
    investigation_id: str,
    format: str = Query("json", pattern="^(json|md)$"),
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    if not inv.report:
        raise HTTPException(status_code=409, detail="The report is not ready yet")

    if format == "md":
        report = inv.report
        lines = [
            f"# {inv.incident_key} — {inv.title}",
            "",
            f"**Severity:** {inv.severity.upper()} · **Resolution status:** {report.get('resolution_status')}",
            "",
            "## Executive summary",
            report.get("executive_summary", ""),
            "",
            "## Business impact",
            report.get("business_impact", ""),
            "",
            "## Technical summary",
            report.get("technical_summary", ""),
            "",
            "## Root cause",
            report.get("root_cause_statement", ""),
            "",
            "## Recommended remediation",
        ]
        for step in (report.get("recommended_remediation", {}) or {}).get("immediate_mitigation", []):
            lines.append(f"{step.get('order')}. **{step.get('title')}** — {step.get('description')}")
        lines += ["", "## Approval & execution"]
        approval = report.get("approval", {}) or {}
        lines.append(f"- Approval status: {approval.get('status')}")
        lines.append(f"- Executed actions: {len(report.get('executed_actions') or [])}")
        ver = report.get("execution_verification", {}) or {}
        lines.append(f"- Execution verified: {ver.get('verified')} ({ver.get('detail', '')})")
        lines += ["", "## Citations"]
        for c in report.get("citations", []):
            lines.append(f"- {c.get('label')}")
        lines += ["", "## Metrics", json.dumps(report.get("metrics", {}), indent=2)]
        from fastapi.responses import PlainTextResponse

        return PlainTextResponse("\n".join(lines), media_type="text/markdown")
    return inv.report


@router.post("/{investigation_id}/resume", response_model=ResumeResponse)
def resume_investigation(
    investigation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:resume")),
):
    """Resume is driven by the approval or clarification endpoints.

    This endpoint reports the correct next action instead of silently restarting
    a workflow (which could duplicate execution).
    """
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    if inv.status == "awaiting_approval":
        return ResumeResponse(id=inv.id, status=inv.status,
                              message="Submit a decision via POST /approvals/{id}/decision")
    if inv.status in {"awaiting_clarification", "needs_clarification"}:
        return ResumeResponse(id=inv.id, status=inv.status,
                              message="Provide clarification via POST /investigations/{id}/clarify")
    return ResumeResponse(id=inv.id, status=inv.status,
                          message="Nothing to resume; the workflow is not paused.")
