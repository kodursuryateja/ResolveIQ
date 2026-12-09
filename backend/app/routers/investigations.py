"""Investigation / service-request endpoints.

Every read and write passes through tenant isolation.  A customer only sees the
requests they raised, a vendor only requests assigned to their vendor account,
and administrators/responders/approvers are limited to their own organisation.
"""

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
    cancel as cancel_workflow,
    is_running,
    resume_after_clarification,
    start_investigation,
)
from ..db import get_db
from ..models import (
    Approval,
    ExecutionRecord,
    Investigation,
    InvestigationMessage,
    StatusTransition,
    ToolInvocation,
    User,
    Vendor,
    WorkflowEvent,
)
from ..schemas import (
    ApprovalOut,
    AssignmentRequest,
    CancelResponse,
    ExecutionOut,
    InvestigationCreate,
    InvestigationDetail,
    InvestigationSummary,
    LifecycleTransitionRequest,
    MessageCreate,
    MessageOut,
    PaginatedInvestigations,
    ResumeResponse,
    StatusTransitionOut,
    TimelineResponse,
    ToolInvocationOut,
    WorkflowEventOut,
)
from ..security import normalize_role, rate_limiter, require
from ..services.access import (
    LIFECYCLE_STATES,
    can_access_investigation,
    can_transition,
    ensure_investigation,
    investigation_query_for,
    notify,
    notify_org_roles,
    record_transition,
    require_org,
    role_of,
)
from ..services.audit import audit
from ..services.events import TERMINAL_STATUSES

logger = logging.getLogger("resolveiq.investigations")

router = APIRouter(prefix="/investigations", tags=["Investigations"])


def _incident_key(db: Session, org_id: str | None) -> str:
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


def _summary(db: Session, inv: Investigation) -> InvestigationSummary:
    creator = db.get(User, inv.created_by) if inv.created_by else None
    assignee = db.get(User, inv.assigned_to) if inv.assigned_to else None
    vendor = db.get(Vendor, inv.assigned_vendor_id) if inv.assigned_vendor_id else None
    payload = InvestigationSummary.model_validate(inv).model_dump()
    payload["created_by_name"] = creator.name if creator else "System"
    payload["assigned_to_name"] = assignee.name if assignee else None
    payload["assigned_vendor_name"] = vendor.name if vendor else None
    payload["org_id"] = inv.org_id
    return InvestigationSummary(**payload)


def _to_detail(db: Session, inv: Investigation) -> InvestigationDetail:
    payload = _summary(db, inv).model_dump()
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
    org_id = require_org(user)
    if not rate_limiter.allow(f"create:{user.id}"):
        raise HTTPException(status_code=429, detail="Investigation creation rate limit reached")

    inv = Investigation(
        incident_key=_incident_key(db, org_id),
        request=payload.request,
        business_context=payload.business_context,
        provided_services=payload.affected_services,
        created_by=user.id,
        org_id=org_id,
        status="created",
        lifecycle_status="submitted",
        priority="medium",
        created_at=time_now(),
        thread_id=f"inv-{time.time_ns()}",
        plan=[],
        knowledge=[],
        tool_evidence=[],
    )
    inv.thread_id = f"inv-{inv.id}"
    db.add(inv)
    db.commit()
    db.refresh(inv)

    record_transition(db, inv, to_status="submitted", actor=user, from_status=None,
                      note="Service request submitted")
    notify_org_roles(
        db, org_id=org_id, roles={"responder", "admin"},
        title=f"New service request {inv.incident_key}",
        body=payload.request[:300],
        type="request_created",
        link=f"/investigations/{inv.id}",
    )
    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.create",
        resource_type="investigation", resource_id=inv.id, ip=client_ip, org_id=org_id,
        detail=f"{inv.incident_key} created",
    )
    db.commit()
    start_investigation(inv.id)
    return _to_detail(db, inv)


def time_now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


@router.get("", response_model=PaginatedInvestigations)
def list_investigations(
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    severity: str | None = None,
    lifecycle_status: str | None = None,
    assigned: str | None = Query(None, description="me | unassigned | all"),
    q: str | None = None,
):
    stmt = investigation_query_for(user)
    if status:
        stmt = stmt.where(Investigation.status == status)
    if severity:
        stmt = stmt.where(Investigation.severity == severity)
    if lifecycle_status:
        stmt = stmt.where(Investigation.lifecycle_status == lifecycle_status)
    if assigned == "me":
        stmt = stmt.where(Investigation.assigned_to == user.id)
    elif assigned == "unassigned":
        stmt = stmt.where(Investigation.assigned_to.is_(None))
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
    return PaginatedInvestigations(
        items=[_summary(db, inv) for inv in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


@router.get("/{investigation_id}", response_model=InvestigationDetail)
def get_investigation(
    investigation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    return _to_detail(db, ensure_investigation(db, user, investigation_id))


@router.get("/{investigation_id}/timeline", response_model=TimelineResponse)
def get_timeline(
    investigation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = ensure_investigation(db, user, investigation_id)
    events = db.scalars(
        select(WorkflowEvent)
        .where(WorkflowEvent.investigation_id == investigation_id)
        .order_by(WorkflowEvent.seq)
    ).all()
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
    transitions = db.scalars(
        select(StatusTransition)
        .where(StatusTransition.investigation_id == investigation_id)
        .order_by(StatusTransition.created_at)
    ).all()
    messages = db.scalars(
        select(InvestigationMessage)
        .where(InvestigationMessage.investigation_id == investigation_id)
        .order_by(InvestigationMessage.created_at)
    ).all()

    approval_out = None
    if approval:
        approval_out = ApprovalOut.model_validate(approval)
        approval_out.incident_key = inv.incident_key
        approval_out.can_decide = (
            approval.status == "pending"
            and user.role in {"admin", "approver", "responder"}
            and inv.created_by != user.id
        )

    return TimelineResponse(
        investigation=_to_detail(db, inv),
        events=[WorkflowEventOut.model_validate(e) for e in events],
        tool_invocations=[ToolInvocationOut.model_validate(t) for t in invocations],
        approval=approval_out,
        execution=ExecutionOut.model_validate(execution) if execution else None,
        transitions=[StatusTransitionOut.model_validate(t) for t in transitions],
        messages=[MessageOut.model_validate(m) for m in messages],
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

    Authorization is checked before the stream opens; the client authenticates
    with its normal bearer token (fetch-based SSE), so no credentials appear in
    the URL.
    """
    ensure_investigation(db, user, investigation_id)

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
    inv = ensure_investigation(db, user, investigation_id)
    status = cancel_workflow(investigation_id)
    record_transition(db, inv, to_status="closed", actor=user,
                      note="Request cancelled by requester or operator")
    notify(
        db, user_id=inv.created_by, org_id=inv.org_id,
        title=f"{inv.incident_key} was cancelled",
        body="The service request was cancelled. No further workflow actions will execute.",
        type="request_cancelled", link=f"/investigations/{inv.id}",
    )
    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.cancel",
        resource_type="investigation", resource_id=investigation_id,
        ip=request.client.host if request.client else None, org_id=inv.org_id,
        detail=f"status={status}",
    )
    db.commit()
    return CancelResponse(id=investigation_id, status=status,
                          message="Investigation cancelled. No further actions will execute.")


@router.post("/{investigation_id}/clarify", response_model=ResumeResponse)
def clarify(
    investigation_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = ensure_investigation(db, user, investigation_id)
    if role_of(user) not in {"customer", "responder", "admin"}:
        raise HTTPException(status_code=403, detail="Your role cannot provide clarification")
    clarification = str(payload.get("clarification", "")).strip()
    if len(clarification) < 8:
        raise HTTPException(status_code=422, detail="Provide at least a sentence of clarification")
    try:
        resume_after_clarification(investigation_id, clarification[:1500])
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.add(
        InvestigationMessage(
            investigation_id=inv.id, org_id=inv.org_id, author_id=user.id,
            author_name=user.name, author_role=role_of(user), body=clarification[:3000],
        )
    )
    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.clarify",
        resource_type="investigation", resource_id=investigation_id, org_id=inv.org_id,
        detail=clarification[:300],
    )
    db.commit()
    return ResumeResponse(id=investigation_id, status="resumed",
                          message="Clarification applied. Investigation resuming.")


@router.get("/{investigation_id}/report")
def download_report(
    investigation_id: str,
    format: str = Query("json", pattern="^(json|md)$"),
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = ensure_investigation(db, user, investigation_id)
    if not inv.report:
        raise HTTPException(status_code=409, detail="The report is not ready yet")

    if format == "md":
        report = inv.report
        lines = [
            f"# {inv.incident_key} — {inv.title}",
            "",
            f"**Severity:** {inv.severity.upper()} · **Resolution status:** {report.get('resolution_status')}",
            f"**Lifecycle:** {inv.lifecycle_status} · **Priority:** {inv.priority}",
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
    user: User = Depends(require("investigation:read")),
):
    inv = ensure_investigation(db, user, investigation_id)
    if inv.status == "awaiting_approval":
        return ResumeResponse(id=inv.id, status=inv.status,
                              message="Submit a decision via POST /approvals/{id}/decision")
    if inv.status in {"awaiting_clarification", "needs_clarification"}:
        return ResumeResponse(id=inv.id, status=inv.status,
                              message="Provide clarification via POST /investigations/{id}/clarify")
    return ResumeResponse(id=inv.id, status=inv.status,
                          message="Nothing to resume; the workflow is not paused.")


# --------------------------------------------------------------------------- #
# Lifecycle, assignment & collaboration
# --------------------------------------------------------------------------- #
@router.get("/{investigation_id}/transitions", response_model=list[StatusTransitionOut])
def list_transitions(
    investigation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = ensure_investigation(db, user, investigation_id)
    rows = db.scalars(
        select(StatusTransition)
        .where(StatusTransition.investigation_id == inv.id)
        .order_by(StatusTransition.created_at)
    ).all()
    return [StatusTransitionOut.model_validate(r) for r in rows]


@router.post("/{investigation_id}/transition", response_model=StatusTransitionOut)
def transition_status(
    investigation_id: str,
    payload: LifecycleTransitionRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = ensure_investigation(db, user, investigation_id)
    target = payload.to_status.strip().lower()
    if target not in LIFECYCLE_STATES:
        raise HTTPException(status_code=422, detail=f"Unknown lifecycle status '{target}'")
    if not can_transition(user, inv, target):
        raise HTTPException(
            status_code=403,
            detail=f"Role '{role_of(user)}' cannot move this request from "
                   f"'{inv.lifecycle_status}' to '{target}'",
        )
    row = record_transition(db, inv, to_status=target, actor=user, note=payload.note)
    notify(
        db, user_id=inv.created_by, org_id=inv.org_id,
        title=f"{inv.incident_key} is now {target.replace('_', ' ')}",
        body=payload.note or "The service request lifecycle was updated.",
        type="status_change", link=f"/investigations/{inv.id}",
    )
    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.transition",
        resource_type="investigation", resource_id=inv.id, org_id=inv.org_id,
        detail=f"{row.from_status} -> {row.to_status}",
        ip=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(row)
    return StatusTransitionOut.model_validate(row)


@router.post("/{investigation_id}/assign", response_model=InvestigationDetail)
def assign_investigation(
    investigation_id: str,
    payload: AssignmentRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:assign")),
):
    inv = ensure_investigation(db, user, investigation_id)
    if payload.assigned_to is not None:
        assignee = db.get(User, payload.assigned_to)
        if (
            assignee is None
            or assignee.org_id != inv.org_id
            or normalize_role(assignee.role) not in {"responder", "admin"}
        ):
            raise HTTPException(status_code=422, detail="Assignee must be a responder in this organisation")
        inv.assigned_to = assignee.id
    if payload.assigned_vendor_id is not None:
        vendor = db.get(Vendor, payload.assigned_vendor_id)
        if vendor is None or vendor.org_id != inv.org_id:
            raise HTTPException(status_code=422, detail="Vendor does not belong to this organisation")
        inv.assigned_vendor_id = vendor.id
    if payload.priority is not None:
        inv.priority = payload.priority
    if inv.lifecycle_status == "submitted":
        record_transition(db, inv, to_status="triaged", actor=user, note="Assigned for investigation")
    notify(
        db, user_id=inv.created_by, org_id=inv.org_id,
        title=f"{inv.incident_key} was assigned",
        body=payload.note or "A responder or vendor is now working on your request.",
        type="assignment", link=f"/investigations/{inv.id}",
    )
    if inv.assigned_to:
        notify(
            db, user_id=inv.assigned_to, org_id=inv.org_id,
            title=f"You were assigned {inv.incident_key}",
            body=inv.request[:300], type="assignment", link=f"/investigations/{inv.id}",
        )
    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.assign",
        resource_type="investigation", resource_id=inv.id, org_id=inv.org_id,
        detail=f"assigned_to={inv.assigned_to} vendor={inv.assigned_vendor_id} priority={inv.priority}",
        ip=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(inv)
    return _to_detail(db, inv)


@router.get("/{investigation_id}/messages", response_model=list[MessageOut])
def list_messages(
    investigation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("investigation:read")),
):
    inv = ensure_investigation(db, user, investigation_id)
    rows = db.scalars(
        select(InvestigationMessage)
        .where(InvestigationMessage.investigation_id == inv.id)
        .order_by(InvestigationMessage.created_at)
    ).all()
    return [MessageOut.model_validate(r) for r in rows]


@router.post("/{investigation_id}/messages", response_model=MessageOut, status_code=201)
def post_message(
    investigation_id: str,
    payload: MessageCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require("request:comment")),
):
    inv = ensure_investigation(db, user, investigation_id)
    row = InvestigationMessage(
        investigation_id=inv.id, org_id=inv.org_id, author_id=user.id,
        author_name=user.name, author_role=role_of(user), body=payload.body.strip(),
    )
    db.add(row)
    recipients: set[str] = set()
    if inv.created_by and inv.created_by != user.id:
        recipients.add(inv.created_by)
    if inv.assigned_to and inv.assigned_to != user.id:
        recipients.add(inv.assigned_to)
    if inv.assigned_vendor_id:
        vendor_users = db.scalars(
            select(User).where(
                User.org_id == inv.org_id,
                User.vendor_id == inv.assigned_vendor_id,
                User.is_active.is_(True),
            )
        ).all()
        recipients.update(u.id for u in vendor_users if u.id != user.id)
    for recipient in recipients:
        notify(
            db, user_id=recipient, org_id=inv.org_id,
            title=f"New message on {inv.incident_key}",
            body=f"{user.name}: {payload.body[:400]}",
            type="message", link=f"/investigations/{inv.id}",
        )
    audit(
        db, actor=user.email, actor_role=user.role, action="investigation.message",
        resource_type="investigation", resource_id=inv.id, org_id=inv.org_id,
        ip=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(row)
    return MessageOut.model_validate(row)
