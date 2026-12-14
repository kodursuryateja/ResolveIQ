"""Approval decision notifications and requester metadata (Phase 6).

These regressions cover the mandatory end-to-end scenarios:

* A - an approved request notifies the original requester and the approval view
  exposes the requester, request id and submission timestamp.
* B - a rejected request notifies the requester (and the assigned responder,
  whose intervention is required) with the exact required wording.
* C - a change request notifies the requester (and responder).
* D - the notification is durable: a fresh sign-in still sees it unread.
* E - another organisation cannot see or read the notification.
* F - repeating the same decision does not create a second notification.
"""

from __future__ import annotations

import time

from .conftest import PASSWORD, wait_for

APPROVAL_TIMEOUT = 120.0

REQUEST = (
    "Customers are experiencing payment failures, and orders are getting cancelled. "
    "Investigate the issue and recommend a resolution."
)
CONTEXT = "Failures started this morning around 09:00 UTC."


def _create_and_wait(client, headers) -> str:
    response = client.post(
        "/api/investigations",
        json={"request": REQUEST, "business_context": CONTEXT, "affected_services": ["payment-service"]},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    investigation_id = response.json()["id"]
    paused = wait_for(
        client, investigation_id, headers, {"awaiting_approval", "failed"}, timeout=APPROVAL_TIMEOUT
    )
    assert paused["status"] == "awaiting_approval", paused.get("error")
    return investigation_id


def _pending_approval(client, headers, investigation_id: str) -> dict:
    timeline = client.get(f"/api/investigations/{investigation_id}/timeline", headers=headers)
    assert timeline.status_code == 200, timeline.text
    body = timeline.json()
    assert body["approval"] is not None
    return body["approval"]


def _assign(client, investigation_id: str, responder_id: str) -> None:
    response = client.post(
        f"/api/investigations/{investigation_id}/assign",
        json={"assigned_to": responder_id, "note": "Assigned for follow-up"},
        headers=_admin_tokens(client),
    )
    assert response.status_code == 200, response.text


_admin_headers: dict[str, str] = {}


def _admin_tokens(client) -> dict[str, str]:
    if not _admin_headers:
        login = client.post(
            "/api/auth/login", json={"email": "admin@resolveiq.demo", "password": PASSWORD}
        )
        assert login.status_code == 200, login.text
        _admin_headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    return _admin_headers


def _responder_id(client) -> str:
    response = client.get("/api/admin/users", headers=_admin_tokens(client))
    assert response.status_code == 200, response.text
    for row in response.json():
        if row["email"] == "responder@resolveiq.demo":
            return row["id"]
    raise AssertionError("responder demo account not found")


def _notification_for(client, headers, approval_id: str) -> dict:
    response = client.get("/api/notifications?limit=200", headers=headers)
    assert response.status_code == 200, response.text
    rows = [n for n in response.json() if n["approval_id"] == approval_id]
    assert rows, f"no notification persisted for approval {approval_id}"
    return rows[0]


def test_approval_request_notifies_org_approvers(client, tokens):
    """The respective administrator/approver is notified when the gate opens."""
    investigation_id = _create_and_wait(client, tokens["customer"])
    approval = _pending_approval(client, tokens["customer"], investigation_id)

    for role in ("approver", "admin"):
        rows = client.get("/api/notifications?limit=200", headers=tokens[role]).json()
        match = [
            row
            for row in rows
            if row["type"] == "approval_required" and row["approval_id"] == approval["id"]
        ]
        assert match, f"{role} was not notified when the approval gate opened"
        assert match[0]["link"] == f"/investigations/{investigation_id}"
        assert match[0]["request_id"] == approval["request_id"]
        assert "administrator or approver" in match[0]["body"]

    # The requester gets a decision notification later, not a request to
    # approve their own action.
    requester_rows = client.get("/api/notifications?limit=200", headers=tokens["customer"]).json()
    assert all(
        row["approval_id"] != approval["id"] or row["type"] != "approval_required"
        for row in requester_rows
    )


def test_approval_exposes_requester_and_notifies_requester(client, tokens):
    investigation_id = _create_and_wait(client, tokens["customer"])
    approval = _pending_approval(client, tokens["customer"], investigation_id)

    # Requester identity and original request metadata are resolved from the
    # persisted relationships, never hardcoded and never the assigned responder.
    detail = client.get(f"/api/approvals/{approval['id']}", headers=tokens["approver"])
    assert detail.status_code == 200, detail.text
    view = detail.json()
    assert view["requester_name"] == "Tom Whitfield"
    assert view["requester_email"] == "customer@resolveiq.demo"
    assert view["requester_job_title"] == "Business Requester"
    assert view["requester_org"] == "Northwind Retail"
    assert view["request_id"] == view["incident_key"]
    assert view["request_id"]
    assert view["request_title"]
    assert view["request_submitted_at"]
    assert view["approval_requested_at"]
    assert view["assigned_responder_name"] != view["requester_name"]

    decision = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={
            "decision": "approve",
            "note": "Evidence reviewed and approved.",
            "expected_params_hash": approval["params_hash"],
        },
        headers=tokens["approver"],
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["notifications_sent"] == 1

    # Scenario F: repeating the same decision is idempotent and never creates a
    # second notification.
    repeat = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={"decision": "approve", "note": "Retry from a flaky client."},
        headers=tokens["approver"],
    )
    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["notifications_sent"] == 1

    # Scenario A + D: the requester's persisted inbox carries the required copy.
    notification = _notification_for(client, tokens["customer"], approval["id"])
    assert notification["decision"] == "approved"
    assert notification["type"] == "approval_decision"
    assert "Your request has been approved. The proposed remediation action will proceed." in notification["body"]
    assert notification["request_id"] == view["request_id"]
    assert notification["request_title"] == view["request_title"]
    assert notification["actor_name"] == "Ravi Deshmukh"
    assert notification["link"] == f"/investigations/{investigation_id}"
    assert notification["read_at"] is None

    # A brand-new sign-in sees the same durable, unread notification.
    relogin = client.post(
        "/api/auth/login", json={"email": "customer@resolveiq.demo", "password": PASSWORD}
    )
    assert relogin.status_code == 200, relogin.text
    fresh_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}
    fresh = _notification_for(client, fresh_headers, approval["id"])
    assert fresh["id"] == notification["id"]
    assert fresh["read_at"] is None

    # Scenario E: a different organisation can neither read the approval nor the
    # notification, and cannot mark it read.
    assert client.get(
        f"/api/approvals/{approval['id']}", headers=tokens["contoso_customer"]
    ).status_code == 404
    foreign_list = client.get("/api/notifications?limit=200", headers=tokens["contoso_customer"])
    assert foreign_list.status_code == 200
    assert all(row["id"] != notification["id"] for row in foreign_list.json())
    assert client.post(
        f"/api/notifications/{notification['id']}/read", headers=tokens["contoso_customer"]
    ).status_code == 404


def test_rejection_notifies_requester_and_assigned_responder(client, tokens):
    investigation_id = _create_and_wait(client, tokens["customer"])
    _assign(client, investigation_id, _responder_id(client))
    # Wait until the workflow pauses on the approval, then read the approval.
    deadline = time.time() + APPROVAL_TIMEOUT
    approval: dict = {}
    while time.time() < deadline:
        approval = _pending_approval(client, tokens["customer"], investigation_id)
        if approval.get("status") == "pending":
            break
        time.sleep(0.25)
    assert approval["status"] == "pending"

    decision = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={
            "decision": "reject",
            "note": "The rollback plan is incomplete; do not execute this change.",
            "expected_params_hash": approval["params_hash"],
        },
        headers=tokens["approver"],
    )
    assert decision.status_code == 200, decision.text
    # Requester + assigned responder.
    assert decision.json()["notifications_sent"] == 2

    requester_note = _notification_for(client, tokens["customer"], approval["id"])
    assert "The proposed action for your request has been rejected. Review the provided reason for further information." in requester_note["body"]
    assert requester_note["decision"] == "rejected"
    assert requester_note["decision_note"]

    responder_note = _notification_for(client, tokens["responder"], approval["id"])
    assert responder_note["decision"] == "rejected"

    # Approval history preserves the original submission timestamp.
    detail = client.get(f"/api/approvals/{approval['id']}", headers=tokens["approver"])
    assert detail.status_code == 200, detail.text
    original_submitted_at = detail.json()["request_submitted_at"]
    assert original_submitted_at
    history = client.get(f"/api/approvals/{approval['id']}/history", headers=tokens["approver"])
    assert history.status_code == 200, history.text
    preserved = [row for row in history.json() if row["id"] == approval["id"]][0]
    assert preserved["request_submitted_at"] == original_submitted_at
    assert preserved["status"] == "rejected"
    assert preserved["decided_by_name"] == "Ravi Deshmukh"


def test_change_request_notifies_requester_and_responder(client, tokens):
    investigation_id = _create_and_wait(client, tokens["customer"])
    _assign(client, investigation_id, _responder_id(client))
    deadline = time.time() + APPROVAL_TIMEOUT
    approval: dict = {}
    while time.time() < deadline:
        approval = _pending_approval(client, tokens["customer"], investigation_id)
        if approval.get("status") == "pending":
            break
        time.sleep(0.25)
    assert approval["status"] == "pending"

    decision = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={
            "decision": "request_changes",
            "note": "Add a verified rollback step before this can proceed.",
            "modification_request": "Add a verified rollback step",
            "expected_params_hash": approval["params_hash"],
        },
        headers=tokens["approver"],
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["notifications_sent"] == 2

    requester_note = _notification_for(client, tokens["customer"], approval["id"])
    assert "Additional information or changes are required before the proposed action can be approved." in requester_note["body"]
    assert requester_note["decision"] == "changes_requested"

    responder_note = _notification_for(client, tokens["responder"], approval["id"])
    assert responder_note["decision"] == "changes_requested"


def test_unread_notifications_are_scoped_to_the_signed_in_user(client, tokens):
    """The sign-in pop-up requests unread rows only; the API must scope them."""
    investigation_id = _create_and_wait(client, tokens["customer"])
    approval = _pending_approval(client, tokens["customer"], investigation_id)

    unread = client.get("/api/notifications?unread_only=true&limit=200", headers=tokens["approver"])
    assert unread.status_code == 200, unread.text
    rows = unread.json()
    target = [row for row in rows if row["approval_id"] == approval["id"]]
    assert target, "the approver's approval notification must be unread at sign-in"
    assert all(row["read_at"] is None for row in rows)

    before = client.get("/api/notifications/unread-count", headers=tokens["approver"]).json()["unread"]
    assert before >= 1

    marked = client.post(f"/api/notifications/{target[0]['id']}/read", headers=tokens["approver"])
    assert marked.status_code == 200, marked.text
    after = client.get("/api/notifications/unread-count", headers=tokens["approver"]).json()["unread"]
    assert after == before - 1

    remaining = client.get(
        "/api/notifications?unread_only=true&limit=200", headers=tokens["approver"]
    ).json()
    assert all(row["id"] != target[0]["id"] for row in remaining)

    # A different organisation's sign-in pop-up must never surface that row.
    foreign = client.get(
        "/api/notifications?unread_only=true&limit=200", headers=tokens["contoso_customer"]
    )
    assert foreign.status_code == 200
    assert all(row["id"] != target[0]["id"] for row in foreign.json())
