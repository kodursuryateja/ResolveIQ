"""Human-in-the-loop approval centre.

Approval enforcement is server-side only:
* authentication, role, organisation and assignment are checked,
* the action parameter hash is re-checked (any change invalidates approval),
* a requester cannot approve their own request (separation of duties),
* rejected requests can never reach the execution node,
* a duplicate decision returns the stored decision instead of executing twice.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..agents.workflow import resume_after_approval
from ..db import get_db
from ..models import Approval, Investigation, Notification, Organization, User
from ..schemas import ApprovalDecision, ApprovalOut
from ..security import can_approve, has_permission, require
from ..services.access import (
    approval_query_for,
    can_access_investigation,
    notify,
    record_transition,
    role_of,
)
from ..services.audit import audit

router = APIRouter(prefix="/approvals", tags=["Approvals"])

_APPROVAL_COPY: dict[str, tuple[str, str]] = {
    "approved": (
        "Request approved",
        "Your request has been approved. The proposed remediation action will proceed.",
    ),
    "rejected": (
        "Request rejected",
        "The proposed action for your request has been rejected. Review the provided reason for further information.",
    ),
    "changes_requested": (
        "Changes requested",
        "Additional information or changes are required before the proposed action can be approved.",
    ),
}

_EMAIL_VISIBLE_ROLES = {"admin", "responder", "approver"}


class _ApprovalContext:
    """Batch-loaded records used to enrich approvals without N+1 queries."""

    def __init__(self, db: Session, approvals: list[Approval]):
        inv_ids = {a.investigation_id for a in approvals}
        self.investigations = {
            inv.id: inv
            for inv in db.scalars(select(Investigation).where(Investigation.id.in_(inv_ids))).all()
        } if inv_ids else {}
        user_ids = {
            uid
            for inv in self.investigations.values()
            for uid in (inv.created_by, inv.assigned_to)
            if uid
        }
        self.users = {
            u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()
        } if user_ids else {}
        org_ids = {inv.org_id for inv in self.investigations.values() if inv.org_id}
        self.organizations = {
            o.id: o for o in db.scalars(select(Organization).where(Organization.id.in_(org_ids))).all()
        } if org_ids else {}
        approval_ids = [a.id for a in approvals]
        self.notification_counts = {
            approval_id: int(count)
            for approval_id, count in db.execute(
                select(Notification.approval_id, func.count(Notification.id))
                .where(
                    Notification.approval_id.in_(approval_ids),
                    Notification.type == "approval_decision",
                )
                .group_by(Notification.approval_id)
            ).all()
        } if approval_ids else {}


def _out(
    db: Session,
    approval: Approval,
    user: User,
    context: _ApprovalContext | None = None,
) -> ApprovalOut:
    ctx = context or _ApprovalContext(db, [approval])
    inv = ctx.investigations.get(approval.investigation_id)
    requester = ctx.users.get(inv.created_by) if inv and inv.created_by else None
    responder = ctx.users.get(inv.assigned_to) if inv and inv.assigned_to else None
    organization = ctx.organizations.get(inv.org_id) if inv and inv.org_id else None

    out = ApprovalOut.model_validate(approval)
    out.incident_key = inv.incident_key if inv else None
    out.request_id = inv.incident_key if inv else None
    out.request_title = inv.title if inv else None
    out.request_status = inv.lifecycle_status if inv else None
    out.request_priority = inv.priority if inv else None
    out.request_submitted_at = inv.created_at if inv else None
    out.approval_requested_at = approval.requested_at
    if requester is not None:
        out.requester_id = requester.id
        out.requester_name = requester.name
        out.requester_job_title = requester.title
        # Work email is only exposed to the requester and authorised staff.
        if requester.id == user.id or role_of(user) in _EMAIL_VISIBLE_ROLES:
            out.requester_email = requester.email
    if organization is not None:
        out.requester_org = organization.name
    out.assigned_responder_name = responder.name if responder else None
    if not out.assigned_responder_name:
        out.assigned_responder_name = "Unassigned"
    if inv is not None:
        out.proposed_action = f"{approval.action_type.replace('_', ' ').capitalize()}: {approval.target}"
    out.notifications_sent = ctx.notification_counts.get(approval.id, 0)
    blocked: str | None = None
    if approval.status != "pending":
        blocked = "not_pending"
    elif inv is None:
        blocked = "request_unavailable"
    elif not can_access_investigation(user, inv):
        blocked = "tenant_scope"
    elif inv.created_by == user.id:
        blocked = "separation_of_duties"
    elif not has_permission(user.role, "approval:decide"):
        blocked = "missing_permission"
    elif not can_approve(user.role, approval.risk):
        blocked = "risk_ceiling"
    out.can_decide = blocked is None
    out.decision_blocked_reason = blocked
    return out


@router.get("", response_model=list[ApprovalOut])
def list_approvals(
    db: Session = Depends(get_db),
    user: User = Depends(require("approval:read")),
    status: str | None = Query("pending"),
    limit: int = Query(50, ge=1, le=200),
):
    stmt = approval_query_for(user).order_by(Approval.requested_at.desc()).limit(limit)
    if status and status != "all":
        stmt = stmt.where(Approval.status == status)
    rows = list(db.scalars(stmt).all())
    context = _ApprovalContext(db, rows)
    return [_out(db, a, user, context) for a in rows]


@router.get("/{approval_id}", response_model=ApprovalOut)
def get_approval(
    approval_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("approval:read")),
):
    approval = db.get(Approval, approval_id)
    inv = db.get(Investigation, approval.investigation_id) if approval else None
    if approval is None or not can_access_investigation(user, inv):
        raise HTTPException(status_code=404, detail="Approval request not found")
    return _out(db, approval, user)


@router.post("/{approval_id}/decision", response_model=ApprovalOut)
def decide(
    approval_id: str,
    payload: ApprovalDecision,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require("approval:decide")),
):
    approval = db.get(Approval, approval_id)
    inv = db.get(Investigation, approval.investigation_id) if approval else None
    if approval is None or not can_access_investigation(user, inv):
        raise HTTPException(status_code=404, detail="Approval request not found")

    # Separation of duties: the person who raised the request cannot decide it.
    if inv is not None and inv.created_by == user.id:
        audit(
            db, actor=user.email, actor_role=user.role, action="approval.decision",
            resource_type="approval", resource_id=approval.id, outcome="denied",
            detail="Requester attempted to approve their own request",
            ip=request.client.host if request.client else None, org_id=inv.org_id,
        )
        raise HTTPException(
            status_code=403,
            detail="Separation of duties: you cannot approve a request you raised.",
        )

    # Idempotency: the same decision from the same user is not re-applied.
    if approval.status != "pending":
        if approval.decided_by == user.id:
            return _out(db, approval, user)
        raise HTTPException(
            status_code=409,
            detail=f"This approval is already '{approval.status}' and cannot be decided again.",
        )

    if payload.decision == "approve":
        if not can_approve(user.role, approval.risk):
            audit(
                db, actor=user.email, actor_role=user.role, action="approval.decision",
                resource_type="approval", resource_id=approval.id, outcome="denied",
                detail=f"Role cannot approve risk level '{approval.risk}'",
                ip=request.client.host if request.client else None,
                org_id=inv.org_id if inv else None,
            )
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Role '{role_of(user)}' is not authorised to approve '{approval.risk}' risk actions. "
                    f"Allowed roles: {', '.join(sorted(_roles_for(approval.risk)))}"
                ),
            )
        if payload.expected_params_hash and payload.expected_params_hash != approval.params_hash:
            raise HTTPException(
                status_code=409,
                detail="The action parameters changed after you loaded this request; approval refused.",
            )
        if inv is None or inv.status not in {"awaiting_approval", "approved"}:
            raise HTTPException(
                status_code=409,
                detail=f"Investigation is not awaiting approval (status={inv.status if inv else 'missing'}).",
            )

    new_status = {
        "approve": "approved",
        "reject": "rejected",
        "request_changes": "changes_requested",
    }[payload.decision]
    now = datetime.now(timezone.utc)

    # Conditional transition: exactly one concurrent submission can win. A
    # repeated submission never re-applies the decision or re-notifies anyone.
    applied = db.execute(
        update(Approval)
        .where(Approval.id == approval.id, Approval.status == "pending")
        .values(
            status=new_status,
            decided_at=now,
            decided_by=user.id,
            decided_by_name=user.name,
            decision_note=payload.note,
            modification_request=payload.modification_request,
            updated_at=now,
        )
    )
    if not applied.rowcount:
        db.rollback()
        db.refresh(approval)
        if approval.decided_by == user.id:
            return _out(db, approval, user)
        raise HTTPException(
            status_code=409,
            detail=f"This approval is already '{approval.status}' and cannot be decided again.",
        )
    db.refresh(approval)

    # The decision ends the approval pause; the workflow then moves on. For a
    # rejection or a change request the next state is still "in progress",
    # never "resolved".
    if inv is not None and inv.lifecycle_status == "awaiting_approval":
        record_transition(
            db,
            inv,
            to_status="in_progress",
            actor=user,
            note=f"Approval {new_status.replace('_', ' ')} by {user.name}",
            from_status="awaiting_approval",
        )

    # Durable notifications for the original requester and, when their
    # intervention is required, the assigned responder. Both are written in the
    # same transaction as the decision.
    title, message = _APPROVAL_COPY[new_status]
    reason = payload.modification_request or payload.note
    body = message if not reason else f"{message}\n\nReason: {reason}"
    recipients: list[str] = []
    if inv is not None:
        if inv.created_by:
            recipients.append(inv.created_by)
        if new_status != "approved" and inv.assigned_to:
            recipients.append(inv.assigned_to)
    for recipient_id in dict.fromkeys(recipients):
        if recipient_id == user.id:
            continue
        recipient = db.get(User, recipient_id)
        if recipient is None or not recipient.is_active:
            continue
        if inv is not None and recipient.org_id != inv.org_id:
            continue
        notify(
            db,
            user_id=recipient.id,
            org_id=inv.org_id if inv else None,
            title=title,
            body=body,
            type="approval_decision",
            link=f"/investigations/{approval.investigation_id}",
            approval_id=approval.id,
            request_id=inv.incident_key if inv else None,
            request_title=inv.title if inv else None,
            decision=new_status,
            actor_name=user.name,
            decision_note=reason,
            request_status=inv.lifecycle_status if inv else None,
            dedupe_key=f"approval-decision:{approval.id}",
        )

    audit(
        db, actor=user.email, actor_role=user.role, action=f"approval.{payload.decision}",
        resource_type="approval", resource_id=approval.id, org_id=inv.org_id if inv else None,
        detail=f"{approval.action_type} on {approval.target} - risk={approval.risk}"
               + (f" - note: {reason}" if reason else ""),
        ip=request.client.host if request.client else None,
        meta={"investigation_id": approval.investigation_id, "params_hash": approval.params_hash},
        commit=False,
    )
    db.commit()
    db.refresh(approval)

    decision_payload = {
        "decision": payload.decision,
        "note": payload.note,
        "modification_request": payload.modification_request,
        "approval_id": approval.id,
        "decided_by": user.email,
        "decided_by_name": user.name,
        "decided_at": now.isoformat(),
    }
    try:
        resume_after_approval(approval.investigation_id, decision_payload)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return _out(db, approval, user)


@router.get("/{approval_id}/history", response_model=list[ApprovalOut])
def approval_history(
    approval_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("approval:read")),
):
    approval = db.get(Approval, approval_id)
    inv = db.get(Investigation, approval.investigation_id) if approval else None
    if approval is None or not can_access_investigation(user, inv):
        raise HTTPException(status_code=404, detail="Approval request not found")
    rows = list(db.scalars(
        select(Approval)
        .where(Approval.investigation_id == approval.investigation_id)
        .order_by(Approval.requested_at.desc())
    ).all())
    context = _ApprovalContext(db, rows)
    return [_out(db, a, user, context) for a in rows]


def _roles_for(risk: str) -> set[str]:
    from ..security import RISK_APPROVAL_MATRIX

    return RISK_APPROVAL_MATRIX.get(risk, {"admin"})
