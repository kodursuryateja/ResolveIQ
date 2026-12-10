"""Phase 3: job-title catalogue and secure role assignment.

A job title only *requests* a role.  These tests prove that neither public
registration nor a profile edit can grant privileged permissions, and that only
an administrator of the same tenant can approve a pending request.
"""

from __future__ import annotations

import uuid

PASSWORD = "StrongPassword2026"


def _email() -> str:
    return f"phase3-{uuid.uuid4().hex[:10]}@example.test"


def _register(client, *, job_title_id: str | None = "business_user", custom: str | None = None,
              org: str = "RESOLVEIQ-NORTHWIND") -> dict:
    payload = {
        "name": "Phase Three User",
        "email": _email(),
        "password": PASSWORD,
        "organization_code": org,
    }
    if job_title_id is not None:
        payload["job_title_id"] = job_title_id
    if custom is not None:
        payload["custom_job_title"] = custom
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_catalogue_is_public_and_maps_titles_without_granting(client):
    response = client.get("/api/auth/job-titles")
    assert response.status_code == 200
    body = response.json()
    titles = {row["id"]: row for row in body["titles"]}
    assert {"business_user", "software_engineer", "it_manager",
            "organization_administrator", "vendor_representative", "other"} <= set(titles)
    assert titles["software_engineer"]["requested_role"] == "responder"
    assert titles["it_manager"]["requested_role"] == "approver"
    assert titles["organization_administrator"]["requested_role"] == "admin"
    assert titles["business_user"]["requested_role"] == "customer"
    assert titles["software_engineer"]["requires_verification"] is True
    assert titles["business_user"]["requires_verification"] is False
    assert {group["name"] for group in body["groups"]} >= {
        "Business and customer", "Technical", "Management", "Administrative", "Vendor", "Other",
    }


def test_technical_title_requests_but_never_grants_responder(client):
    body = _register(client, job_title_id="software_engineer")
    user = body["user"]
    assert user["role"] == "customer"
    assert user["requested_role"] == "responder"
    assert user["role_status"] == "pending"
    assert "investigation:assign" not in body["permissions"]
    assert "user:manage" not in body["permissions"]

    headers = {"Authorization": f"Bearer {body['access_token']}"}
    admin_only = client.get("/api/admin/users", headers=headers)
    assert admin_only.status_code == 403


def test_unknown_title_and_custom_other_are_validated(client):
    unknown = client.post(
        "/api/auth/register",
        json={
            "name": "Unknown Title",
            "email": _email(),
            "password": PASSWORD,
            "organization_code": "RESOLVEIQ-NORTHWIND",
            "job_title_id": "chief-galactic-officer",
        },
    )
    assert unknown.status_code == 422

    other = client.post(
        "/api/auth/register",
        json={
            "name": "Other Title",
            "email": _email(),
            "password": PASSWORD,
            "organization_code": "RESOLVEIQ-NORTHWIND",
            "job_title_id": "other",
        },
    )
    assert other.status_code == 422
    assert "Describe your job title" in other.text

    valid = _register(client, job_title_id="other", custom="Payroll Coordinator")
    assert valid["user"]["role"] == "customer"
    assert valid["user"]["title"] == "Payroll Coordinator"
    assert valid["user"]["job_title_id"] == "other"


def test_profile_edit_requests_role_but_cannot_escalate(client):
    body = _register(client, job_title_id="business_user")
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    response = client.patch(
        "/api/auth/profile",
        json={"job_title_id": "organization_administrator"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    me = response.json()
    assert me["role"] == "customer"
    assert me["requested_role"] == "admin"
    assert me["role_status"] == "pending"
    assert client.get("/api/admin/users", headers=headers).status_code == 403


def test_admin_approves_role_request_inside_own_tenant(client, tokens):
    body = _register(client, job_title_id="site_reliability_engineer")
    user_id = body["user"]["id"]

    pending = client.get("/api/admin/role-requests?status=pending", headers=tokens["admin"])
    assert pending.status_code == 200
    assert any(row["id"] == user_id for row in pending.json())

    # A customer can never decide a role request.
    forged = client.post(
        f"/api/admin/role-requests/{user_id}/decision",
        json={"decision": "approve", "role": "admin"},
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert forged.status_code == 403

    # Another tenant's administrator cannot even see the account.
    cross = client.post(
        f"/api/admin/role-requests/{user_id}/decision",
        json={"decision": "approve", "role": "admin"},
        headers=tokens["contoso_admin"],
    )
    assert cross.status_code == 404

    approved = client.post(
        f"/api/admin/role-requests/{user_id}/decision",
        json={"decision": "approve", "role": "responder", "note": "verified in test"},
        headers=tokens["admin"],
    )
    assert approved.status_code == 200, approved.text
    updated = approved.json()
    assert updated["role"] == "responder"
    assert updated["role_status"] == "approved"

    relogin = client.post(
        "/api/auth/login",
        json={"email": body["user"]["email"], "password": PASSWORD},
    )
    assert relogin.status_code == 200
    assert "investigation:assign" in relogin.json()["permissions"]


def test_admin_can_reject_and_role_is_unchanged(client, tokens):
    body = _register(client, job_title_id="it_manager")
    user_id = body["user"]["id"]
    rejected = client.post(
        f"/api/admin/role-requests/{user_id}/decision",
        json={"decision": "reject", "note": "not authorised for this tenant"},
        headers=tokens["admin"],
    )
    assert rejected.status_code == 200, rejected.text
    updated = rejected.json()
    assert updated["role"] == "customer"
    assert updated["role_status"] == "rejected"

    # A second decision on a closed request is refused.
    again = client.post(
        f"/api/admin/role-requests/{user_id}/decision",
        json={"decision": "approve", "role": "approver"},
        headers=tokens["admin"],
    )
    assert again.status_code == 409


def test_admin_created_user_keeps_title_and_role_separate(client, tokens):
    email = _email()
    created = client.post(
        "/api/admin/users",
        json={
            "name": "Admin Created",
            "email": email,
            "password": PASSWORD,
            "role": "approver",
            "job_title_id": "devops_engineer",
        },
        headers=tokens["admin"],
    )
    assert created.status_code == 201, created.text
    row = created.json()
    assert row["role"] == "approver"
    assert row["job_title_id"] == "devops_engineer"
    assert row["requested_role"] == "approver"

    missing = client.post(
        "/api/admin/users",
        json={
            "name": "Bad Vendor",
            "email": _email(),
            "password": PASSWORD,
            "role": "vendor",
        },
        headers=tokens["admin"],
    )
    assert missing.status_code == 422
