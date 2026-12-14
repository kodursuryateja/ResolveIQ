"""Role-aware in-app assistant ("Ask ResolveIQ").

Design rules:

* every answer is computed from records the caller may already read;
* with a Gemini key the reply is composed by the model from a small, explicit
  snapshot (never the whole database), and the mode is disclosed;
* without a key, or when the provider is unavailable, a deterministic answer is
  produced from the same snapshot — the assistant never pretends to call a model;
* the assistant is read-only: it cannot approve, assign, execute or mutate
  anything. Actions are ordinary links the user chooses to follow.
"""

from __future__ import annotations

import json
from collections.abc import Iterable

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agents.llm import LLMClient, LLMError
from ..config import settings
from ..db import get_db
from ..models import Approval, Investigation, Notification, User
from ..schemas import (
    AssistantAnswer,
    AssistantContext,
    AssistantExample,
    AssistantLink,
    AssistantMessage,
    AssistantOverview,
    AssistantReply,
    AssistantSuggestion,
)
from ..security import has_permission, require
from ..services.access import (
    approval_query_for,
    document_query_for,
    get_org,
    investigation_query_for,
    role_of,
)

router = APIRouter(prefix="/assistant", tags=["Assistant"])

_OPEN_STATUSES = (
    "created",
    "interpreting",
    "planning",
    "investigating",
    "analyzing",
    "resolving",
    "verifying",
    "reporting",
    "awaiting_approval",
    "awaiting_clarification",
    "needs_clarification",
    "executing",
    "approved",
)

_ROLE_LABEL = {
    "customer": "business requester",
    "admin": "administrator",
    "responder": "IT responder",
    "approver": "approver",
    "vendor": "vendor engineer",
}

# Role-specific starter prompts. Each suggestion carries a prompt for the chat,
# and the raise-request examples double as one-click prefills on the form.
_SUGGESTIONS: dict[str, list[tuple[str, str, str | None]]] = {
    "customer": [
        ("What is happening with my requests?", "Summarise the status of my recent requests.", "/incidents"),
        ("Explain the approval step", "When does an administrator approve an action, and why?", None),
        ("How do I raise a clear request?", "What details should I include so my request is not sent back for clarification?", "/investigations/new"),
    ],
    "admin": [
        ("What needs my approval?", "Which approvals are waiting for my decision right now?", "/approvals"),
        ("Show tenant attention", "Summarise open requests and anything blocked in this organisation.", "/incidents"),
        ("Explain separation of duties", "Why can an administrator not approve their own request?", None),
    ],
    "responder": [
        ("Which requests need triage?", "List the open requests that still need a responder.", "/incidents"),
        ("Summarise the tenant queue", "Summarise open incidents and their current status.", "/incidents"),
        ("What evidence is collected?", "Explain how ResolveIQ retrieves knowledge and calls diagnostic tools.", None),
    ],
    "approver": [
        ("What is waiting for approval?", "List pending approvals and their risk levels.", "/approvals"),
        ("Explain high-risk decisions", "What evidence should I review before approving a high-risk action?", None),
        ("Show approval history", "Summarise decisions recorded in this organisation.", "/approvals"),
    ],
    "vendor": [
        ("What is assigned to my vendor?", "Show the requests assigned to my vendor account.", "/incidents"),
        ("Explain the workflow", "How does an investigation reach a vendor?", None),
        ("What happens before execution?", "Why does a human approval gate exist before remediation?", None),
    ],
}

_EXAMPLES: dict[str, list[dict]] = {
    "customer": [
        {
            "title": "Payment failures at checkout",
            "request": (
                "Customers are experiencing payment failures, and orders are getting cancelled. "
                "Investigate the issue and recommend a resolution."
            ),
            "services": ["payment-service", "checkout-api"],
            "context": "Failures started this morning around 09:00 UTC after a deployment.",
        },
        {
            "title": "Employees cannot sign in",
            "request": (
                "Employees are unable to log in to the internal application. Investigate the "
                "cause and recommend a fix."
            ),
            "services": ["identity-service"],
            "context": "The failures affect every employee, not one team.",
        },
        {
            "title": "Vague report (clarification)",
            "request": "The application is not working properly. Fix it.",
            "services": [],
            "context": None,
        },
    ],
    "admin": [
        {
            "title": "Checkout errors after peak campaign",
            "request": (
                "Checkout error rates doubled after the peak campaign started. Investigate the "
                "payment path, quantify the business impact and recommend a remediation."
            ),
            "services": ["checkout-api", "payment-service"],
            "context": "The spike started at 18:00 UTC and checkout conversion is falling.",
        },
        {
            "title": "SSO logins rejected",
            "request": (
                "The identity service is rejecting SSO logins for the finance team. Investigate "
                "the cause and propose a low-risk remediation."
            ),
            "services": ["identity-service"],
            "context": "Observed after a certificate rotation this morning.",
        },
        {
            "title": "Reconciliation job breached SLA",
            "request": (
                "The nightly reconciliation job missed its SLA and the ledger is behind. "
                "Investigate the cause and recommend how to catch up safely."
            ),
            "services": ["ledger-service", "order-service"],
            "context": "The backlog is growing by roughly 4,000 records per hour.",
        },
    ],
    "responder": [
        {
            "title": "Checkout 502s after deploy",
            "request": (
                "Checkout requests started returning 502s immediately after the 09:00 deployment. "
                "Investigate the failing path and recommend a safe rollback or fix."
            ),
            "services": ["checkout-api", "payment-service"],
            "context": "Release 2026.12.13-1 was rolled out at 09:00 UTC.",
        },
        {
            "title": "Order queue backlog",
            "request": (
                "The order worker queue has crossed ten thousand pending messages. Investigate "
                "the saturation and recommend how to drain it without losing orders."
            ),
            "services": ["order-service"],
            "context": "Queue wait time is now above eight minutes.",
        },
        {
            "title": "Gateway latency in the EU",
            "request": (
                "API gateway latency in the EU region is above two seconds for most calls. "
                "Identify the bottleneck and recommend a remediation."
            ),
            "services": ["api-gateway"],
            "context": "Latency increased after the regional routing change.",
        },
    ],
    "approver": [
        {
            "title": "Payment rollback risk review",
            "request": (
                "A payment gateway rollback is proposed after intermittent capture failures. "
                "Assess the risk, evidence and rollback plan, then recommend whether it should proceed."
            ),
            "services": ["payment-service"],
            "context": "The change is marked high risk and affects live checkout.",
        },
        {
            "title": "High-risk firewall change",
            "request": (
                "A firewall rule change for the API gateway is pending verification. Review the "
                "evidence and recommend whether it is safe to approve."
            ),
            "services": ["api-gateway"],
            "context": "The rule change affects inbound access to production.",
        },
        {
            "title": "Order hotfix approval",
            "request": (
                "An order-service hotfix is ready to deploy after a queue saturation incident. "
                "Review the verification evidence and recommend the approval decision."
            ),
            "services": ["order-service"],
            "context": "A rollback plan exists and has been tested in staging.",
        },
    ],
    "vendor": [
        {
            "title": "Vendor webhook failures",
            "request": (
                "Our vendor webhook deliveries are failing for order updates. Investigate the "
                "integration and recommend the next step."
            ),
            "services": ["notification-service"],
            "context": "The failures started after the vendor rotated its signing key.",
        },
        {
            "title": "Expiring vendor certificate",
            "request": (
                "The certificate used by the vendor API endpoint expires tomorrow. Investigate "
                "the impact and recommend a safe rotation."
            ),
            "services": ["api-gateway"],
            "context": "Only the vendor integration is affected.",
        },
        {
            "title": "Assigned integration returning 401",
            "request": (
                "The assigned integration is returning 401 responses for every request. "
                "Investigate whether credentials or scopes changed."
            ),
            "services": ["identity-service"],
            "context": "The vendor rotated credentials last week.",
        },
    ],
}


def _suggestions(role: str) -> list[AssistantSuggestion]:
    rows = _SUGGESTIONS.get(role, _SUGGESTIONS["customer"])
    return [AssistantSuggestion(title=title, prompt=prompt, href=href) for title, prompt, href in rows]


def _examples(role: str) -> list[AssistantExample]:
    return [AssistantExample(**row) for row in _EXAMPLES.get(role, _EXAMPLES["customer"])]


def _snapshot(db: Session, user: User) -> dict:
    """Small, permission-filtered dataset the assistant may reason about."""
    role = role_of(user)
    accessible = investigation_query_for(user)
    total = int(db.scalar(select(func.count()).select_from(accessible.subquery())) or 0)
    open_stmt = investigation_query_for(user).where(Investigation.status.in_(_OPEN_STATUSES))
    open_total = int(db.scalar(select(func.count()).select_from(open_stmt.subquery())) or 0)
    open_rows = db.scalars(
        accessible.where(Investigation.status.in_(_OPEN_STATUSES))
        .order_by(Investigation.created_at.desc())
        .limit(6)
    ).all()
    latest = db.scalars(
        investigation_query_for(user).order_by(Investigation.created_at.desc()).limit(6)
    ).all()

    approvals_stmt = approval_query_for(user).where(Approval.status == "pending")
    pending_total = int(
        db.scalar(select(func.count()).select_from(approvals_stmt.subquery())) or 0
    )
    approvals = db.scalars(approvals_stmt.limit(6)).all()
    approval_rows = []
    for approval in approvals:
        inv = db.get(Investigation, approval.investigation_id)
        approval_rows.append(
            {
                "incident": inv.incident_key if inv else None,
                "title": inv.title if inv else None,
                "action": approval.action_type,
                "risk": approval.risk,
                "status": approval.status,
            }
        )

    unread = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user.id, Notification.read_at.is_(None)
            )
        )
        or 0
    )
    knowledge = int(
        db.scalar(select(func.count()).select_from(document_query_for(user, db).subquery())) or 0
    )
    organization = get_org(db, user)
    return {
        "name": user.name,
        "role": role,
        "role_label": _ROLE_LABEL.get(role, role),
        "org_name": organization.name if organization else None,
        "total_requests": total,
        "open_requests": open_total,
        "recent_requests": [
            {
                "incident": inv.incident_key,
                "title": inv.title,
                "status": inv.status,
                "priority": inv.priority,
            }
            for inv in (open_rows or latest)
        ],
        "pending_approvals": approval_rows,
        "pending_approval_count": pending_total,
        "unread_notifications": unread,
        "knowledge_documents": knowledge,
    }


def _links(user: User) -> list[AssistantLink]:
    role = role_of(user)
    links: list[AssistantLink] = []
    if has_permission(user.role, "investigation:create"):
        links.append(AssistantLink(label="Raise a request", href="/investigations/new"))
    if role in {"admin", "responder", "approver"}:
        links.append(AssistantLink(label="Approval queue", href="/approvals"))
    links.append(AssistantLink(label="All requests", href="/incidents"))
    return links[:3]


def _deterministic_reply(db: Session, user: User, message: str, snapshot: dict) -> str:
    text = message.lower()
    role = role_of(user)
    if any(word in text for word in ("approve", "approval", "waiting", "decision", "queue")):
        pending = snapshot["pending_approvals"]
        pending_count = snapshot["pending_approval_count"]
        if pending_count == 0:
            return (
                "There are no pending approvals you can see right now. When an investigation proposes "
                "a state-changing action it pauses, and the organisation's authorised approvers are "
                "notified before anything executes."
            )
        lines = [
            f"{pending_count} approval request(s) are visible to you. Each one pauses the workflow "
            "until an authorised administrator or approver in your organisation decides:"
        ]
        for row in pending[:4]:
            lines.append(
                f"· {row['incident']} — {str(row['action']).replace('_', ' ')} "
                f"({row['risk']} risk) · {row['title']}"
            )
        lines.append("Open the Approval queue to review the exact parameters, evidence and rollback plan.")
        return "\n".join(lines)

    if "clarif" in text:
        return (
            "If a request is genuinely ambiguous, the interpretation agent pauses the workflow and "
            "asks for the missing detail instead of guessing. The requester sees a highlighted "
            "clarification card, and the request resumes only after a specific answer is submitted."
        )

    if any(word in text for word in ("request", "incident", "investigation", "status", "open")):
        recent = snapshot["recent_requests"]
        if not recent:
            return (
                "There are no requests visible to your account yet. Raise one from "
                "New request and the agents will interpret, investigate and report back."
            )
        lines = [f"You can see {snapshot['total_requests']} request(s) in {snapshot['org_name'] or 'your organisation'}:"]
        for row in recent[:5]:
            lines.append(f"· {row['incident']} — {row['title']} · {str(row['status']).replace('_', ' ')}")
        if snapshot["pending_approval_count"]:
            lines.append(
                f"{snapshot['pending_approval_count']} of these are waiting at the human approval gate."
            )
        return "\n".join(lines)

    if "example" in text or "try" in text:
        titles = ", ".join(item.title for item in _examples(role))
        return f"Here are role-specific examples you can try: {titles}. Open New request to prefill one in a click."

    return (
        f"I am the ResolveIQ assistant for {snapshot['name']} ({snapshot['role_label']}). "
        f"You can see {snapshot['total_requests']} request(s), {snapshot['pending_approval_count']} pending "
        f"approval(s) and {snapshot['unread_notifications']} unread notification(s). I can summarise "
        "requests, explain the approval gate or point you to the right workspace. I never execute "
        "or approve anything myself."
    )


def _llm_reply(user: User, message: str, snapshot: dict) -> AssistantAnswer | None:
    if not settings.llm_configured:
        return None

    system = (
        "You are ResolveIQ's in-app assistant. Answer from the supplied JSON context only. "
        "Be concise (maximum 120 words), use plain business language, never invent incident "
        "IDs or numbers, and never claim anything was executed or approved. State-changing "
        "actions always require a human administrator or approver. If the context is "
        "insufficient, say what the user can check next."
    )
    prompt = (
        f"User question: {message}\n\n"
        f"Accessible context (already permission-filtered):\n{json.dumps(snapshot, default=str)[:6000]}"
    )
    try:
        return LLMClient().generate_json(
            system=system,
            prompt=prompt,
            schema=AssistantAnswer,
            temperature=0.2,
            max_output_tokens=600,
        )
    except LLMError:
        return None


@router.get("", response_model=AssistantOverview)
def overview(
    user: User = Depends(require("investigation:read")),
    db: Session = Depends(get_db),
):
    role = role_of(user)
    snapshot = _snapshot(db, user)
    first_name = (user.name or "there").split()[0]
    return AssistantOverview(
        greeting=f"{first_name}, I can summarise your workspace and explain what needs attention.",
        role=role,
        org_name=snapshot["org_name"],
        mode="live" if settings.llm_configured else "deterministic",
        notice=(
            "Read-only assistant. It only sees records you can already access and never "
            "approves or executes anything."
        ),
        suggestions=_suggestions(role),
        examples=_examples(role),
        context=AssistantContext(
            open_requests=snapshot["open_requests"],
            pending_approvals=snapshot["pending_approval_count"],
            unread_notifications=snapshot["unread_notifications"],
            knowledge_documents=snapshot["knowledge_documents"],
        ),
    )


@router.post("/chat", response_model=AssistantReply)
def chat(
    payload: AssistantMessage,
    user: User = Depends(require("investigation:read")),
    db: Session = Depends(get_db),
):
    role = role_of(user)
    snapshot = _snapshot(db, user)
    answer = _llm_reply(user, payload.message, snapshot)
    if answer is not None:
        follow_ups: Iterable[str] = answer.follow_ups or []
        suggestions = [
            AssistantSuggestion(title=text[:80], prompt=text[:400])
            for text in list(follow_ups)[:3]
            if text.strip()
        ]
        return AssistantReply(
            reply=answer.reply,
            mode="live",
            suggestions=suggestions or _suggestions(role)[:2],
            links=_links(user),
        )
    return AssistantReply(
        reply=_deterministic_reply(db, user, payload.message, snapshot),
        mode="deterministic",
        suggestions=_suggestions(role)[:2],
        links=_links(user),
    )
