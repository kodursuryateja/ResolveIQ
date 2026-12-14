"""Tenant isolation, lifecycle rules and shared authorization helpers.

Every router that can return a business record must go through these helpers.
Frontend guards are cosmetic only.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from ..models import (
    Approval,
    Investigation,
    KnowledgeDocument,
    Notification,
    Organization,
    StatusTransition,
    User,
)
from ..security import normalize_role

LIFECYCLE_STATES = (
    "submitted",
    "triaged",
    "in_progress",
    "awaiting_customer",
    "awaiting_approval",
    "resolved",
    "closed",
    "failed",
    "escalated",
)

ALLOWED_LIFECYCLE_TRANSITIONS: dict[str, set[str]] = {
    "submitted": {"triaged", "in_progress", "escalated", "closed"},
    "triaged": {"in_progress", "escalated", "closed"},
    "in_progress": {"awaiting_customer", "awaiting_approval", "resolved", "escalated", "failed"},
    "awaiting_customer": {"in_progress", "closed", "escalated"},
    "awaiting_approval": {"in_progress", "resolved", "escalated"},
    "resolved": {"closed", "in_progress"},
    "escalated": {"in_progress", "closed"},
    "failed": {"in_progress", "closed"},
    "closed": set(),
}

CUSTOMER_TRANSITIONS = {"closed"}
RESPONDER_TRANSITIONS = set(LIFECYCLE_STATES) - {"closed"}

_UNSET = object()


def role_of(user: User) -> str:
    return normalize_role(user.role)


def get_org(db: Session, user: User) -> Organization | None:
    return db.get(Organization, user.org_id) if user.org_id else None


def require_org(user: User) -> str:
    if not user.org_id:
        raise HTTPException(status_code=403, detail="Your account is not attached to an organisation")
    return user.org_id


def investigation_query_for(user: User) -> Select:
    """Return the only investigations a user is allowed to read."""
    role = role_of(user)
    stmt = select(Investigation)
    if role == "admin":
        return stmt.where(Investigation.org_id == user.org_id)
    if role in {"responder", "approver"}:
        return stmt.where(Investigation.org_id == user.org_id)
    if role == "vendor":
        if not user.vendor_id:
            return stmt.where(Investigation.id.is_(None))
        return stmt.where(
            Investigation.org_id == user.org_id,
            Investigation.assigned_vendor_id == user.vendor_id,
        )
    # customer (including legacy requester/viewer aliases) sees only their own.
    return stmt.where(
        Investigation.org_id == user.org_id,
        Investigation.created_by == user.id,
    )


def can_access_investigation(user: User, inv: Investigation | None) -> bool:
    if inv is None:
        return False
    if inv.org_id != user.org_id:
        return False
    role = role_of(user)
    if role in {"admin", "responder", "approver"}:
        return True
    if role == "vendor":
        return bool(user.vendor_id) and inv.assigned_vendor_id == user.vendor_id
    return inv.created_by == user.id


def ensure_investigation(db: Session, user: User, investigation_id: str) -> Investigation:
    inv = db.get(Investigation, investigation_id)
    if inv is None or not can_access_investigation(user, inv):
        # Deliberately 404 for cross-tenant reads so resource existence is not leaked.
        raise HTTPException(status_code=404, detail="Investigation not found")
    return inv


def approval_query_for(user: User) -> Select:
    stmt = select(Approval).join(
        Investigation, Approval.investigation_id == Investigation.id
    ).where(Investigation.org_id == user.org_id)
    role = role_of(user)
    if role == "vendor":
        if not user.vendor_id:
            return stmt.where(Approval.id.is_(None))
        return stmt.where(Investigation.assigned_vendor_id == user.vendor_id)
    if role == "customer":
        return stmt.where(Investigation.created_by == user.id)
    return stmt


def can_access_approval(db: Session, user: User, approval: Approval | None) -> bool:
    if approval is None:
        return False
    inv = db.get(Investigation, approval.investigation_id)
    return can_access_investigation(user, inv)


def document_query_for(user: User, db: Session) -> Select:
    """Documents a user may list/search. Public seed knowledge is shared."""
    role = role_of(user)
    base = select(KnowledgeDocument)
    if role in {"admin", "responder", "approver"}:
        return base.where(
            or_(
                KnowledgeDocument.org_id == user.org_id,
                KnowledgeDocument.visibility == "public",
                KnowledgeDocument.org_id.is_(None),
            )
        )
    return base.where(
        or_(
            KnowledgeDocument.visibility == "public",
            KnowledgeDocument.org_id.is_(None),
        )
    )


def can_access_document(user: User, doc: KnowledgeDocument | None) -> bool:
    if doc is None:
        return False
    role = role_of(user)
    if doc.visibility == "public" or doc.org_id is None:
        return True
    if doc.org_id != user.org_id:
        return False
    if role in {"admin", "responder", "approver"}:
        return True
    return role in set(doc.allowed_roles or [])


def allowed_document_ids(db: Session, user: User) -> set[str]:
    return {d.id for d in db.scalars(document_query_for(user, db)).all()}


def org_investigation_ids(db: Session, org_id: str | None) -> list[str]:
    if not org_id:
        return []
    return [row for row in db.scalars(select(Investigation.id).where(Investigation.org_id == org_id)).all()]


def record_transition(
    db: Session,
    inv: Investigation,
    *,
    to_status: str,
    actor: User | None,
    note: str | None = None,
    from_status: str | None | object = _UNSET,
) -> StatusTransition:
    previous = inv.lifecycle_status if from_status is _UNSET else from_status
    row = StatusTransition(
        investigation_id=inv.id,
        org_id=inv.org_id,
        from_status=previous,
        to_status=to_status,
        note=(note or "")[:2000] or None,
        actor_id=actor.id if actor else None,
        actor_name=actor.name if actor else "System",
        actor_role=role_of(actor) if actor else "system",
    )
    inv.lifecycle_status = to_status
    if to_status in {"resolved", "closed", "failed"}:
        inv.closed_at = datetime.now(timezone.utc)
    db.add(row)
    return row


def notify(
    db: Session,
    *,
    user_id: str | None,
    org_id: str | None,
    title: str,
    body: str = "",
    type: str = "info",
    link: str | None = None,
    approval_id: str | None = None,
    request_id: str | None = None,
    request_title: str | None = None,
    decision: str | None = None,
    actor_name: str | None = None,
    decision_note: str | None = None,
    request_status: str | None = None,
    dedupe_key: str | None = None,
) -> Notification | None:
    if not user_id:
        return None
    row = Notification(
        user_id=user_id,
        org_id=org_id,
        type=type,
        title=title[:240],
        body=body[:4000],
        link=link,
        approval_id=approval_id,
        request_id=request_id,
        request_title=request_title[:240] if request_title else None,
        decision=decision,
        actor_name=actor_name,
        decision_note=decision_note,
        request_status=request_status,
        dedupe_key=dedupe_key,
    )
    db.add(row)
    return row


def notify_org_roles(
    db: Session,
    *,
    org_id: str | None,
    roles: set[str],
    title: str,
    body: str = "",
    type: str = "info",
    link: str | None = None,
    approval_id: str | None = None,
    request_id: str | None = None,
    request_title: str | None = None,
) -> int:
    if not org_id:
        return 0
    users = db.scalars(
        select(User).where(User.org_id == org_id, User.is_active.is_(True))
    ).all()
    count = 0
    for user in users:
        if role_of(user) in roles:
            notify(
                db,
                user_id=user.id,
                org_id=org_id,
                title=title,
                body=body,
                type=type,
                link=link,
                approval_id=approval_id,
                request_id=request_id,
                request_title=request_title,
            )
            count += 1
    return count


def can_transition(user: User, inv: Investigation, to_status: str) -> bool:
    role = role_of(user)
    if to_status not in LIFECYCLE_STATES:
        return False
    if to_status not in ALLOWED_LIFECYCLE_TRANSITIONS.get(inv.lifecycle_status, set()):
        return False
    if role in {"admin", "responder"}:
        return True
    if role == "customer":
        return inv.created_by == user.id and to_status in CUSTOMER_TRANSITIONS
    if role == "approver":
        return to_status in {"resolved", "escalated", "closed"}
    return False


def sync_workflow_lifecycle(inv: Investigation, workflow_status: str, db: Session) -> None:
    """Mirror workflow pauses/completion into the customer-facing lifecycle.

    Only forward states are applied; a human transition is never overwritten by
    a stale worker.
    """
    mapping = {
        "awaiting_approval": "awaiting_approval",
        "awaiting_clarification": "awaiting_customer",
        "needs_clarification": "awaiting_customer",
        "completed": "resolved",
        # Completion is not resolution: an approval or a demo execution still
        # requires verification, so the request stays in progress.
        "partially_completed": "in_progress",
        "rejected": "in_progress",
        "failed": "failed",
        "cancelled": "closed",
    }
    target = mapping.get(workflow_status)
    if not target or inv.lifecycle_status == target:
        return
    if inv.lifecycle_status in {"closed", "resolved"} and target not in {"closed"}:
        return
    previous = inv.lifecycle_status
    inv.lifecycle_status = target
    if target in {"resolved", "closed", "failed"}:
        inv.closed_at = datetime.now(timezone.utc)
    db.add(
        StatusTransition(
            investigation_id=inv.id,
            org_id=inv.org_id,
            from_status=previous,
            to_status=target,
            note=f"Workflow status: {workflow_status}",
            actor_name="Workflow runtime",
            actor_role="system",
        )
    )
