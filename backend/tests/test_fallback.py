"""Deterministic reasoning must still produce specific, honest wording.

Without a live model these functions are the entire reasoning path, so a generic
"Unspecified service disruption" title is a product defect, not cosmetic polish.
"""

from __future__ import annotations

from app.agents import fallback


def test_order_cancellation_is_classified_and_titled_specifically():
    interpretation = fallback.interpret("orders has automatically been canceled", None, [])

    assert interpretation.incident_type == "payment_failure"
    # Honest wording: the report mentions cancellations, not payment capture,
    # so the title must not invent a payment failure.
    assert interpretation.title == "Order processing disruption cancelling customer orders"
    assert interpretation.severity == "critical"


def test_payment_report_keeps_the_payment_title():
    interpretation = fallback.interpret(
        "Payment captures are failing at the checkout and revenue is at risk", None, []
    )

    assert interpretation.incident_type == "payment_failure"
    assert interpretation.title == "Payment capture failures impacting orders and revenue"


def test_order_cancellation_noun_is_detected():
    interpretation = fallback.interpret("Order cancellations are rising after the release", None, [])

    assert interpretation.incident_type == "payment_failure"
    assert interpretation.title == "Order processing disruption cancelling customer orders"


def test_unknown_request_gets_a_useful_title_not_a_placeholder():
    interpretation = fallback.interpret("Something odd happened last week", None, [])

    assert interpretation.incident_type == "unknown"
    assert interpretation.title == "Service disruption requiring triage"
    assert "Unspecified" not in interpretation.title


def test_placeholder_titles_are_repaired_from_the_request(client):
    """Legacy rows must not keep showing 'Unspecified service disruption'."""
    from app.db import SessionLocal
    from app.migrations import _repair_placeholder_titles
    from app.models import Investigation

    with SessionLocal() as session:
        inv = Investigation(
            incident_key="INC-REPAIR-TEST",
            request="orders has automatically been canceled",
            title="Unspecified service disruption",
            status="awaiting_clarification",
            mode="deterministic",
            thread_id="test-repair-thread",
        )
        session.add(inv)
        session.commit()
        inv_id = inv.id

    _repair_placeholder_titles()

    with SessionLocal() as session:
        row = session.get(Investigation, inv_id)
        assert row is not None
        assert row.title == "Order processing disruption cancelling customer orders"
        assert row.interpretation.get("title") == row.title
        session.delete(row)
        session.commit()
