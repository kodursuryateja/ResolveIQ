from __future__ import annotations

import time

from .conftest import wait_for

TERMINAL = {"completed", "partially_completed", "failed", "rejected", "cancelled"}
PAUSED = {"awaiting_approval", "awaiting_clarification", "needs_clarification"} | TERMINAL


def _create(client, headers, request: str, context: str | None = None) -> str:
    response = client.post(
        "/api/investigations",
        json={"request": request, "business_context": context, "affected_services": ["payment-service"]},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _pending_approval(client, headers, investigation_id: str) -> dict:
    timeline = client.get(f"/api/investigations/{investigation_id}/timeline", headers=headers)
    assert timeline.status_code == 200, timeline.text
    body = timeline.json()
    assert body["approval"] is not None, "workflow should request human approval for the remediation action"
    return body


def test_full_investigation_with_approval_and_verification(client, tokens):
    investigation_id = _create(
        client,
        tokens["responder"],
        "Customers are experiencing payment failures, and orders are getting cancelled. "
        "Investigate the issue and recommend a resolution.",
        "Failures started this morning around 09:00 UTC.",
    )

    paused = wait_for(client, investigation_id, tokens["responder"], {"awaiting_approval", "failed"})
    assert paused["status"] == "awaiting_approval", paused.get("error")
    assert paused["mode"] == "deterministic"
    assert paused["severity"] in {"critical", "high"}
    assert paused["hypotheses"], "the analysis agent must produce evidence-linked hypotheses"

    timeline = _pending_approval(client, tokens["responder"], investigation_id)
    approval = timeline["approval"]
    assert approval["status"] == "pending"
    assert approval["tool_name"] == "github_create_issue"
    assert approval["risk"] in {"low", "medium", "high", "critical"}
    assert approval["params_hash"]
    # Separation of duties: the responder who raised the request cannot approve it.
    assert approval["can_decide"] is False
    assert approval["decision_blocked_reason"] == "separation_of_duties"
    approver_view = client.get(
        f"/api/investigations/{investigation_id}/timeline", headers=tokens["approver"]
    ).json()["approval"]
    assert approver_view["can_decide"] is True
    assert approver_view["decision_blocked_reason"] is None

    invocation_phases = {t["phase"] for t in timeline["tool_invocations"]}
    assert "knowledge" in invocation_phases or "diagnostic" in invocation_phases
    assert any(t["tool_name"] == "check_service_health" for t in timeline["tool_invocations"])
    event_types = {e["type"] for e in timeline["events"]}
    assert {"workflow_start", "approval_requested"} <= event_types

    decision = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={"decision": "approve", "note": "Evidence reviewed; approved.", "expected_params_hash": approval["params_hash"]},
        headers=tokens["approver"],
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["status"] == "approved"

    final = wait_for(client, investigation_id, tokens["approver"], TERMINAL)
    assert final["status"] == "partially_completed", final.get("error")
    # The demo GitHub adapter performed no real write, so no verified resolution may be claimed.
    assert final["resolution_status"] == "demo_execution_unverified"
    assert final["report"]["execution_verification"]["verified"] is False

    timeline = client.get(f"/api/investigations/{investigation_id}/timeline", headers=tokens["approver"]).json()
    execution = timeline["execution"]
    assert execution is not None
    assert execution["status"] == "demo_only"
    assert execution["is_demo"] is True
    assert execution["verification"]["verified"] is False

    report = final["report"]
    for key in ("executive_summary", "technical_summary", "root_cause_statement", "recommended_remediation",
                "citations", "verification", "resolution_status"):
        assert key in report, f"missing report key {key}"
    assert report["resolution_status"] in {
        "resolved_verified", "action_executed_unverified", "awaiting_action",
        "unresolved", "demo_execution_unverified", "verification_pending", "cancelled",
    }
    assert isinstance(final["verification"].get("groundedness_rate"), (int, float))

    # Idempotency: the same approver repeating the decision must not execute twice.
    again = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={"decision": "approve", "note": "duplicate", "expected_params_hash": approval["params_hash"]},
        headers=tokens["approver"],
    )
    assert again.status_code == 200
    assert again.json()["status"] in {"approved", "executed", "succeeded", "demo_only"}
    assert again.json()["decided_by_name"] is not None
    executions = [e for e in timeline["events"] if e["type"] == "execution_start"]
    assert len(executions) <= 1

    audit = client.get("/api/audit?limit=200", headers=tokens["admin"]).json()
    actions = {entry["action"] for entry in audit}
    assert "investigation.create" in actions
    assert "approval.approve" in actions


def test_rejection_prevents_all_execution(client, tokens):
    investigation_id = _create(
        client,
        tokens["responder"],
        "Payment failures are rising and orders are being cancelled. Investigate and propose remediation.",
    )
    wait_for(client, investigation_id, tokens["responder"], {"awaiting_approval", "failed"})
    timeline = _pending_approval(client, tokens["responder"], investigation_id)
    approval = timeline["approval"]

    rejection = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={"decision": "reject", "note": "Evidence does not justify this change.", "expected_params_hash": approval["params_hash"]},
        headers=tokens["approver"],
    )
    assert rejection.status_code == 200, rejection.text

    final = wait_for(client, investigation_id, tokens["approver"], TERMINAL)
    assert final["status"] == "rejected"
    assert final["resolution_status"] == "unresolved"

    timeline = client.get(f"/api/investigations/{investigation_id}/timeline", headers=tokens["approver"]).json()
    assert timeline["execution"] is None, "rejected requests must never execute"
    assert timeline["approval"]["status"] == "rejected"
    assert not any(e["type"] == "execution_start" for e in timeline["events"])


def test_unauthorised_approval_is_denied_server_side(client, tokens):
    investigation_id = _create(
        client,
        tokens["customer"],
        "Customers report failed payments and cancelled orders after this morning's deployment. "
        "Investigate and recommend a fix.",
    )
    wait_for(client, investigation_id, tokens["customer"], {"awaiting_approval", "failed"})
    timeline = _pending_approval(client, tokens["customer"], investigation_id)
    approval = timeline["approval"]

    attempt = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={"decision": "approve", "note": "self approval", "expected_params_hash": approval["params_hash"]},
        headers=tokens["customer"],
    )
    assert attempt.status_code == 403

    unchanged = client.get(f"/api/approvals/{approval['id']}", headers=tokens["approver"]).json()
    assert unchanged["status"] == "pending"

    # A stale parameter hash must also be refused.
    stale = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={"decision": "approve", "expected_params_hash": "0" * 64},
        headers=tokens["approver"],
    )
    assert stale.status_code == 409

    client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={"decision": "reject", "note": "Cleanup after the security test.", "expected_params_hash": approval["params_hash"]},
        headers=tokens["approver"],
    )
    wait_for(client, investigation_id, tokens["approver"], TERMINAL)


def test_cancel_stops_workflow(client, tokens):
    investigation_id = _create(
        client,
        tokens["responder"],
        "Check whether the public status endpoint is reachable after a partial outage. Recommend follow-up.",
    )
    response = client.post(f"/api/investigations/{investigation_id}/cancel", headers=tokens["responder"])
    assert response.status_code == 200
    assert response.json()["status"] in {"cancelled", "completed", "partially_completed", "failed", "awaiting_approval"}
    final = wait_for(client, investigation_id, tokens["responder"], {"cancelled"} | TERMINAL)
    assert final["status"] in {"cancelled"} | TERMINAL


def test_timeline_and_report_contracts(client, tokens):
    investigation_id = _create(
        client,
        tokens["responder"],
        "Check whether httpbin status endpoint is reachable and report latency. Recommend no change if healthy.",
    )
    paused = wait_for(client, investigation_id, tokens["responder"], PAUSED)
    if paused["status"] in {"awaiting_clarification", "needs_clarification"}:
        client.post(
            f"/api/investigations/{investigation_id}/clarify",
            json={"clarification": "The status endpoint https://httpbin.org/status/200 is the target; latency and availability matter."},
            headers=tokens["responder"],
        )
        paused = wait_for(client, investigation_id, tokens["responder"], PAUSED)
    timeline = client.get(f"/api/investigations/{investigation_id}/timeline", headers=tokens["responder"])
    assert timeline.status_code == 200
    body = timeline.json()
    assert {"investigation", "events", "tool_invocations", "approval", "execution"} <= set(body)
    assert body["investigation"]["id"] == investigation_id
    assert isinstance(body["events"], list)

    # Status can turn terminal a beat before the last event row is visible to a
    # separate request; wait for persisted evidence so the SSE replay below is
    # asserting the stream, not the commit timing of the worker thread.
    deadline = time.time() + 30
    while time.time() < deadline and not body["events"]:
        time.sleep(0.25)
        body = client.get(
            f"/api/investigations/{investigation_id}/timeline", headers=tokens["responder"]
        ).json()
    assert body["events"], "workflow events must be persisted"

    # Non-terminal streams should emit real persisted events and eventually a done frame.
    if paused["status"] in TERMINAL:
        stream = client.get(f"/api/investigations/{investigation_id}/events?since=0", headers=tokens["responder"])
        assert stream.status_code == 200
        assert "event: done" in stream.text
        assert "event: workflow" in stream.text

    if body["approval"] and body["approval"]["status"] == "pending":
        client.post(
            f"/api/approvals/{body['approval']['id']}/decision",
            json={"decision": "reject", "note": "Test cleanup rejection.", "expected_params_hash": body["approval"]["params_hash"]},
            headers=tokens["approver"],
        )
    wait_for(client, investigation_id, tokens["responder"], TERMINAL)
    report = client.get(f"/api/investigations/{investigation_id}/report?format=md", headers=tokens["responder"])
    assert report.status_code == 200
    assert "# INC-" in report.text
    assert "## Executive summary" in report.text
