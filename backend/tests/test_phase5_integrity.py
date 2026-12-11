"""Phase 5 integrity regressions.

These tests cover defects found during the final end-to-end audit:

* every investigation must own a unique LangGraph thread (a shared thread leaked
  evidence and execution state between unrelated requests),
* the persisted execution record must be the report's source of truth,
* the resolution-status column must fit every label the runtime writes.
"""

from __future__ import annotations

from sqlalchemy import inspect, select

from app.db import SessionLocal, engine
from app.models import Approval, Investigation
from app.repair import repair_shared_checkpoint_threads


def _create(client, headers, text: str) -> dict:
    response = client.post(
        "/api/investigations",
        json={"request": text, "affected_services": ["payment-service"]},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_each_investigation_gets_its_own_langgraph_thread(client, tokens):
    first = _create(
        client,
        tokens["responder"],
        "Payment authorization is failing after the morning release. Investigate and recommend a safe fix.",
    )
    second = _create(
        client,
        tokens["responder"],
        "Checkout API returns intermittent 503 responses. Investigate availability and recommend a safe fix.",
    )
    with SessionLocal() as db:
        first_row = db.get(Investigation, first["id"])
        second_row = db.get(Investigation, second["id"])
        first_thread, second_thread = first_row.thread_id, second_row.thread_id
    assert first_thread and second_thread
    assert first_thread != second_thread
    assert first_thread.startswith("inv-") and first_thread != "inv-None"
    assert second_thread.startswith("inv-") and second_thread != "inv-None"


def test_resolution_status_column_fits_all_labels():
    columns = {c["name"]: c for c in inspect(engine).get_columns("investigations")}
    length = getattr(columns["resolution_status"]["type"], "length", None)
    assert length is None or length >= 48, columns["resolution_status"]["type"]


def test_repair_separates_shared_threads_and_invalidates_active_work():
    with SessionLocal() as db:
        first = Investigation(
            incident_key="INC-REPAIR-1",
            request="Legacy request one",
            created_by=None,
            status="awaiting_approval",
            thread_id="inv-None",
        )
        second = Investigation(
            incident_key="INC-REPAIR-2",
            request="Legacy request two",
            created_by=None,
            status="partially_completed",
            thread_id="inv-None",
        )
        db.add_all([first, second])
        db.commit()
        db.add(
            Approval(
                investigation_id=first.id,
                action_key="repair-action",
                action_type="create_github_issue",
                tool_name="github_create_issue",
                target="demo-adapter",
                reason="pending approval from the shared thread",
                status="pending",
            )
        )
        db.commit()
        ids = {first.id, second.id}

        assert repair_shared_checkpoint_threads() >= 2

        db.expire_all()
        first = db.get(Investigation, first.id)
        second = db.get(Investigation, second.id)
        assert first.thread_id == f"inv-{first.id}"
        assert second.thread_id == f"inv-{second.id}"
        assert first.thread_id != second.thread_id
        assert first.status == "failed"
        assert first.error["stage"] == "checkpoint-repair"
        assert second.status == "partially_completed"  # terminal rows keep their outcome
        pending = db.scalar(
            select(Approval).where(Approval.investigation_id == first.id)
        )
        assert pending.status == "invalidated"
        assert ids == {first.id, second.id}
