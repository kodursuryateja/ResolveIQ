"""Role-aware assistant: examples, read-only answers and tenant scoping."""

from __future__ import annotations


def test_overview_is_tailored_to_the_role(client, tokens):
    admin = client.get("/api/assistant", headers=tokens["admin"])
    assert admin.status_code == 200, admin.text
    body = admin.json()
    assert body["role"] == "admin"
    assert body["mode"] in {"live", "deterministic"}
    assert any("approval" in item["title"].lower() for item in body["suggestions"])
    assert any(example["title"].startswith("Checkout") for example in body["examples"])
    assert body["context"]["pending_approvals"] >= 0
    assert "never approves or executes anything" in body["notice"]

    customer = client.get("/api/assistant", headers=tokens["customer"]).json()
    assert customer["role"] == "customer"
    titles = [example["title"] for example in customer["examples"]]
    assert any("Payment" in title for title in titles)
    assert all("Checkout errors" not in title for title in titles)

    approver = client.get("/api/assistant", headers=tokens["approver"]).json()
    assert approver["role"] == "approver"
    assert any("risk" in item["title"].lower() for item in approver["examples"])
    assert any("High-risk" in example["title"] for example in approver["examples"])


def test_chat_answers_from_permitted_records(client, tokens):
    response = client.post(
        "/api/assistant/chat",
        json={"message": "Which approvals are waiting for my decision?"},
        headers=tokens["approver"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "deterministic"
    assert "approval" in body["reply"].lower()
    assert any(link["href"] == "/approvals" for link in body["links"])


def test_assistant_never_leaks_another_tenant(client, tokens):
    overview = client.get("/api/assistant", headers=tokens["contoso_customer"])
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["org_name"] == "Contoso Health"
    assert body["context"]["pending_approvals"] == 0

    reply = client.post(
        "/api/assistant/chat",
        json={"message": "Summarise every request in the system."},
        headers=tokens["contoso_customer"],
    )
    assert reply.status_code == 200, reply.text
    text = reply.json()["reply"]
    assert "Northwind" not in text
    assert "INC-2026-0015" not in text
    assert "Tom Whitfield" not in text


def test_assistant_rejects_empty_or_oversized_messages(client, tokens):
    empty = client.post("/api/assistant/chat", json={"message": ""}, headers=tokens["customer"])
    assert empty.status_code == 422
    oversized = client.post(
        "/api/assistant/chat", json={"message": "x" * 1300}, headers=tokens["customer"]
    )
    assert oversized.status_code == 422
