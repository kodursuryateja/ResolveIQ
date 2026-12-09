"""Human-in-the-loop approval centre.

Approval enforcement is server-side only:
* permission and risk authority are checked from the authenticated user,
* the action parameter hash is re-checked (any change invalidates approval),
* rejected requests can never reach the execution node,
* a duplicate decision returns the stored decision instead of executing twice.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.workflow import resume_after_approval
from ..db import get_db
from ..models import Approval, Investigation, User
from ..schemas import ApprovalDecision, ApprovalOut
from ..security import can_approve, get_current_user, has_permission, require
from ..services.audit import audit

router = APIRouter(prefix="/approvals", tags=["Human-in-the-loop"])


def _out(db: Session, approval: Approval, user: User) -> ApprovalOut:
    inv = db.get(Investigation, approval.investigation_id)
    out = ApprovalOut.model_validate(approval)
    out.incident_key = inv.incident_key if inv else None
    out.can_decide = (
        approval.status == "pending"
        and has_permission(user.role, "approval:decide")
        and can_approve(user.role, approval.risk)
    )
    return out


@router.get("", response_model=list[ApprovalOut])
def list_approvals(
    db: Session = Depends(get_db),
    user: User = Depends(require("approval:read")),
    status: str | None = Query("pending"),
    limit: int = Query(50, ge=1, le=200),
):
    stmt = select(Approval).order_by(Approval.requested_at.desc()).limit(limit)
    if status and status != "all":
        stmt = stmt.where(Approval.status == status)
    rows = db.scalars(stmt).all()
    return [_out(db, a, user) for a in rows]


@router.get("/{approval_id}", response_model=ApprovalOut)
def get_approval(
    approval_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("approval:read")),
):
    approval = db.get(Approval, approval_id)
    if approval is None:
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
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found")

    inv = db.get(Investigation, approval.investigation_id)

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
            )
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Role '{user.role}' is not authorised to approve '{approval.risk}' risk actions. "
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

    now = datetime.now(timezone.utc)
    approval.decided_at = now
    approval.decided_by = user.id
    approval.decided_by_name = user.name
    approval.decision_note = payload.note
    approval.modification_request = payload.modification_request

    if payload.decision == "approve":
        approval.status = "approved"
    elif payload.decision == "reject":
        if not payload.note:
            raise HTTPException(
                status_code=422, detail="A rejection reason is required for the audit trail"
            )
        approval.status = "rejected"
    else:
        if not payload.modification_request and not payload.note:
            raise HTTPException(
                status_code=422, detail="Describe the modification you are requesting"
            )
        approval.status = "changes_requested"
    db.commit()
    db.refresh(approval)

    audit(
        db, actor=user.email, actor_role=user.role, action=f"approval.{payload.decision}",
        resource_type="approval", resource_id=approval.id,
        detail=f"{approval.action_type} on {approval.target} · risk={approval.risk}"
               + (f" · note: {payload.note}" if payload.note else ""),
        ip=request.client.host if request.client else None,
        meta={"investigation_id": approval.investigation_id, "params_hash": approval.params_hash},
    )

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
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found")
    rows = db.scalars(
        select(Approval)
        .where(Approval.investigation_id == approval.investigation_id)
        .order_by(Approval.requested_at.desc())
    ).all()
    return [_out(db, a, user) for a in rows]


def _roles_for(risk: str) -> set[str]:
    from ..security import RISK_APPROVAL_MATRIX

    return RISK_APPROVAL_MATRIX.get(risk, {"admin"})
