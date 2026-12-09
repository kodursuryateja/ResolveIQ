"""Phase 2 security tests: registration, tenant isolation, lifecycle, sessions.

These exercise the API directly, never the React guards.
"""

from __future__ import annotations

import uuid

from .conftest import PASSWORD


def _create(client, headers, request: str) -> dict:
    response = client.post(
        "/api/investigations",
        json={"request": request, "affected_services": ["payment-service"]},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _register(client, org_code: str, name: str = "Test Customer") -> dict:
    email = f"user-{uuid.uuid4().hex[:10]}@example.test"
    response = client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": "StrongPassword2026",
            "organization_code": org_code,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_public_registration_never_grants_privileged_role(client):
    email = f"user-{uuid.uuid4().hex[:10]}@example.test"
    response = client.post(
        "/api/auth/register",
        json={
            "name": "Self Registered",
            "email": email,
            "password": "StrongPassword2026",
            "organization_code": "RESOLVEIQ-NORTHWIND",
            "role": "admin",  # must be ignored; public registration is customer-only
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["role"] == "customer"
    assert body["user"]["org_name"] == "Northwind Retail"
    assert "user:manage" not in body["permissions"]


def test_registration_rejects_invalid_org_code_and_weak_password(client):
    email = f"user-{uuid.uuid4().hex[:10]}@example.test"
    bad_org = client.post(
        "/api/auth/register",
        json={"name": "Nope", "email": email, "password": "StrongPassword2026",
              "organization_code": "NOT-A-REAL-CODE"},
    )
    assert bad_org.status_code == 404
    weak = client.post(
        "/api/auth/register",
        json={"name": "Nope", "email": email, "password": "short",
              "organization_code": "RESOLVEIQ-NORTHWIND"},
    )
    assert weak.status_code == 422


def test_cross_tenant_investigation_isolation(client, tokens):
    northwind = _create(
        client, tokens["responder"],
        "Payment failures affecting Northwind checkout. Investigate urgently.",
    )

    # Contoso admin cannot read or list a Northwind investigation.
    assert client.get(
        f"/api/investigations/{northwind['id']}", headers=tokens["contoso_admin"]
    ).status_code == 404
    contoso_list = client.get(
        "/api/investigations?page_size=100", headers=tokens["contoso_admin"]
    ).json()["items"]
    assert all(item["id"] != northwind["id"] for item in contoso_list)

    # Same-tenant responders can read it.
    assert client.get(
        f"/api/investigations/{northwind['id']}", headers=tokens["responder"]
    ).status_code == 200


def test_customer_only_sees_their_own_requests(client, tokens):
    first = _create(
        client, tokens["customer"],
        "My laptop cannot reach the Northwind payment portal. Please investigate.",
    )
    other = _register(client, "RESOLVEIQ-NORTHWIND", "Another Customer")
    headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/api/investigations/{first['id']}", headers=headers).status_code == 404
    items = client.get("/api/investigations?page_size=100", headers=headers).json()["items"]
    assert all(item["id"] != first["id"] for item in items)
    # The owner can read it.
    assert client.get(
        f"/api/investigations/{first['id']}", headers=tokens["customer"]
    ).status_code == 200


def test_vendor_sees_only_assigned_requests(client, tokens):
    inv = _create(
        client, tokens["responder"],
        "Database failover in the vendor-managed cloud platform. Investigate.",
    )
    unassigned = client.get(
        "/api/investigations?page_size=100", headers=tokens["vendor"]
    ).json()["items"]
    assert all(item["id"] != inv["id"] for item in unassigned)

    me = client.get("/api/auth/me", headers=tokens["responder"]).json()["user"]
    assigned = client.post(
        f"/api/investigations/{inv['id']}/assign",
        json={"assigned_to": me["id"], "assigned_vendor_id": "vendor_acme", "priority": "high"},
        headers=tokens["responder"],
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assigned_vendor_name"] == "Acme Cloud Services"

    assert client.get(
        f"/api/investigations/{inv['id']}", headers=tokens["vendor"]
    ).status_code == 200
    visible = client.get(
        "/api/investigations?page_size=100", headers=tokens["vendor"]
    ).json()["items"]
    assert any(item["id"] == inv["id"] for item in visible)


def test_knowledge_document_acl_and_rag_isolation(client, tokens):
    content = (
        b"# Northwind Private Runbook\n\n"
        b"Only Northwind responders may see this internal escalation procedure.\n"
    )
    upload = client.post(
        "/api/knowledge/documents",
        files={"file": ("northwind-private.md", content, "text/markdown")},
        data={"title": "Northwind Private Runbook", "category": "runbook"},
        headers=tokens["responder"],
    )
    assert upload.status_code == 201, upload.text
    document = upload.json()["document"]

    # Contoso admin is in another tenant and must not list, preview or retrieve it.
    assert client.get(
        f"/api/knowledge/documents/{document['id']}", headers=tokens["contoso_admin"]
    ).status_code == 404
    contoso_docs = client.get("/api/knowledge/documents", headers=tokens["contoso_admin"]).json()
    assert all(d["id"] != document["id"] for d in contoso_docs)
    search = client.post(
        "/api/knowledge/search",
        json={"query": "Northwind private escalation procedure", "top_k": 8},
        headers=tokens["contoso_admin"],
    ).json()
    assert all(hit["document_id"] != document["id"] for hit in search["hits"])

    # A Northwind responder can access it.
    assert client.get(
        f"/api/knowledge/documents/{document['id']}", headers=tokens["responder"]
    ).status_code == 200

    client.delete(f"/api/knowledge/documents/{document['id']}", headers=tokens["responder"])


def test_notifications_are_per_user_and_readable(client, tokens):
    before = client.get(
        "/api/notifications/unread-count", headers=tokens["responder"]
    ).json()["unread"]
    _create(
        client, tokens["customer"],
        "The customer portal is timing out for Northwind users. Please investigate.",
    )
    after = client.get(
        "/api/notifications/unread-count", headers=tokens["responder"]
    ).json()["unread"]
    assert after > before
    unread = client.get("/api/notifications?unread_only=true", headers=tokens["responder"]).json()
    assert unread
    assert all(n["read_at"] is None for n in unread)
    marked = client.post("/api/notifications/read-all", headers=tokens["responder"])
    assert marked.status_code == 200
    assert client.get(
        "/api/notifications/unread-count", headers=tokens["responder"]
    ).json()["unread"] == 0


def test_lifecycle_transitions_are_persisted_and_role_checked(client, tokens):
    inv = _create(
        client, tokens["customer"],
        "My invoice is wrong and I cannot download the PDF. Please fix the portal.",
    )
    denied = client.post(
        f"/api/investigations/{inv['id']}/transition",
        json={"to_status": "triaged", "note": "customer cannot triage"},
        headers=tokens["customer"],
    )
    assert denied.status_code == 403

    allowed = client.post(
        f"/api/investigations/{inv['id']}/transition",
        json={"to_status": "escalated", "note": "Escalated by responder"},
        headers=tokens["responder"],
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["to_status"] == "escalated"

    transitions = client.get(
        f"/api/investigations/{inv['id']}/transitions", headers=tokens["responder"]
    ).json()
    assert transitions[0]["to_status"] == "submitted"
    assert any(t["to_status"] == "escalated" for t in transitions)

    # Cross-tenant user must not be able to transition it.
    assert client.post(
        f"/api/investigations/{inv['id']}/transition",
        json={"to_status": "resolved"},
        headers=tokens["contoso_admin"],
    ).status_code == 404


def test_only_admin_can_manage_users_and_assign_roles(client, tokens):
    assert client.get("/api/admin/users", headers=tokens["responder"]).status_code == 200
    assert client.post(
        "/api/admin/users",
        json={"name": "No", "email": "no@example.test", "password": "StrongPassword2026",
              "role": "customer"},
        headers=tokens["responder"],
    ).status_code == 403

    email = f"managed-{uuid.uuid4().hex[:8]}@example.test"
    created = client.post(
        "/api/admin/users",
        json={"name": "Managed User", "email": email, "password": "StrongPassword2026",
              "role": "customer", "title": "Analyst"},
        headers=tokens["admin"],
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]

    promoted = client.patch(
        f"/api/admin/users/{user_id}", json={"role": "responder"},
        headers=tokens["admin"],
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "responder"

    # Contoso admin cannot manage a Northwind user.
    assert client.patch(
        f"/api/admin/users/{user_id}", json={"role": "customer"},
        headers=tokens["contoso_admin"],
    ).status_code == 404


def test_logout_revokes_the_session_and_deactivation_blocks_tokens(client, tokens):
    login = client.post(
        "/api/auth/login",
        json={"email": "customer@resolveiq.demo", "password": PASSWORD},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401

    # Admin deactivates a managed account; its live token stops working.
    email = f"deactivate-{uuid.uuid4().hex[:8]}@example.test"
    created = client.post(
        "/api/admin/users",
        json={"name": "To Deactivate", "email": email, "password": "StrongPassword2026",
              "role": "customer"},
        headers=tokens["admin"],
    ).json()
    victim_login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword2026"},
    )
    assert victim_login.status_code == 200
    victim_headers = {"Authorization": f"Bearer {victim_login.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=victim_headers).status_code == 200
    assert client.delete(
        f"/api/admin/users/{created['id']}", headers=tokens["admin"]
    ).status_code == 200
    assert client.get("/api/auth/me", headers=victim_headers).status_code == 401


def test_approval_list_is_tenant_scoped(client, tokens):
    inv = _create(
        client, tokens["customer"],
        "Northwind checkout failures need a sensitive remediation. Investigate now.",
    )
    contoso_approvals = client.get(
        "/api/approvals?status=all&limit=200", headers=tokens["contoso_admin"]
    ).json()
    assert all(a["investigation_id"] != inv["id"] for a in contoso_approvals)
