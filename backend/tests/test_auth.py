from __future__ import annotations

from .conftest import PASSWORD


def test_health_and_readiness_are_public(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["llm_configured"] is False
    assert body["database"] == "ok"

    ready = client.get("/api/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "ok"


def test_login_success_and_me(client):
    response = client.post("/api/auth/login", json={"email": "responder@resolveiq.demo", "password": PASSWORD})
    assert response.status_code == 200
    session = response.json()
    assert session["token_type"] == "bearer"
    assert session["user"]["role"] == "responder"
    assert "investigation:create" in session["permissions"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {session['access_token']}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "responder@resolveiq.demo"


def test_login_rejects_wrong_password(client):
    response = client.post("/api/auth/login", json={"email": "responder@resolveiq.demo", "password": "not-the-password"})
    assert response.status_code == 401


def test_protected_endpoint_requires_token(client):
    response = client.get("/api/investigations")
    assert response.status_code == 401


def test_demo_accounts_are_available_in_development(client):
    response = client.get("/api/auth/demo-accounts")
    assert response.status_code == 200
    accounts = response.json()["accounts"]
    assert {a["role"] for a in accounts} >= {"admin", "approver", "responder", "customer", "vendor"}
    assert all("password" in a for a in accounts)
    assert all(a.get("demonstration") is True for a in accounts)


def test_rbac_blocks_vendor_from_creating_investigations(client, tokens):
    response = client.post(
        "/api/investigations",
        json={"request": "The application is not working properly. Fix it now please."},
        headers=tokens["vendor"],
    )
    assert response.status_code == 403


def test_rbac_blocks_customer_from_deciding_approvals(client, tokens):
    response = client.post(
        "/api/approvals/does-not-exist/decision",
        json={"decision": "approve"},
        headers=tokens["customer"],
    )
    assert response.status_code == 403


def test_settings_requires_permission(client, tokens):
    assert client.get("/api/settings", headers=tokens["vendor"]).status_code == 403
    assert client.get("/api/settings", headers=tokens["admin"]).status_code == 200


def test_registration_validation_is_human_readable(client):
    """A too-short password must explain the rule, not just say "invalid payload"."""
    response = client.post(
        "/api/auth/register",
        json={
            "name": "Surya Teja",
            "email": "surya.registration@example.com",
            "password": "Surya@1",
            "organization_code": "RESOLVEIQ-NORTHWIND",
            "job_title_id": "software_engineer",
        },
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "8 characters" in error["message"]
    assert error["fields"][0]["loc"] == "body.password"


def test_eight_character_password_is_accepted(client):
    """The documented minimum is eight characters when the other rules are met."""
    response = client.post(
        "/api/auth/register",
        json={
            "name": "Eight Char",
            "email": "eight.characters@example.com",
            "password": "Abcdef1!",
            "organization_code": "RESOLVEIQ-NORTHWIND",
            "job_title_id": "software_engineer",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["user"]["email"] == "eight.characters@example.com"
