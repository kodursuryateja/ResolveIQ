from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.security import can_approve, hash_password, verify_password


@pytest.fixture(scope="module")
def fresh_app():
    from app.main import app

    with TestClient(app) as client:
        yield client


def test_password_hash_roundtrip_and_salt_uniqueness():
    encoded = hash_password("correct horse battery staple")
    assert encoded.startswith("pbkdf2_sha256$")
    assert verify_password("correct horse battery staple", encoded)
    assert not verify_password("wrong password", encoded)
    assert hash_password("same") != hash_password("same"), "per-password salt must produce distinct hashes"


def test_risk_approval_matrix_is_least_privilege():
    assert can_approve("approver", "high")
    assert can_approve("admin", "critical")
    assert not can_approve("responder", "high")
    assert not can_approve("requester", "low")
    assert not can_approve("viewer", "medium")


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/internal",
        "http://10.0.0.5/admin",
        "http://192.168.1.1/",
        "file:///etc/passwd",
        "ftp://example.com/data",
    ],
)
def test_ssrf_guard_blocks_internal_and_unsupported_targets(url):
    from app.tools.health import assert_safe_url

    with pytest.raises(Exception):
        assert_safe_url(url)


def test_ssrf_guard_allows_allowlisted_public_host():
    from app.tools.health import assert_safe_url

    target = assert_safe_url("https://httpbin.org/status/200")
    assert "httpbin.org" in target


def test_verification_rejects_fabricated_citation():
    from app.services.verification import verify_claims

    claims = [
        {
            "id": "c1",
            "text": "The payment gateway returned HTTP 502 five times.",
            "claim_type": "fact",
            "evidence_ids": ["kb:does-not-exist"],
        }
    ]
    result = verify_claims(claims, {})
    assert result["citation_validity_rate"] == 0.0
    assert result["claims"][0]["status"] == "unsupported"
    assert "kb:does-not-exist" in result["claims"][0]["missing_evidence_ids"]


def test_verification_flags_claim_contradicted_by_tool_output():
    import json

    from app.services.verification import verify_claims

    evidence = {
        "tool:x": {
            "kind": "tool",
            "title": "check_service_health",
            "text": json.dumps({"ok": False, "status_code": 503, "status": "error"}),
        }
    }
    claims = [
        {
            "id": "c1",
            "text": "The service is healthy and returned HTTP 200 with no errors.",
            "claim_type": "fact",
            "evidence_ids": ["tool:x"],
        }
    ]
    result = verify_claims(claims, evidence)
    assert result["claims"][0]["status"] == "contradicted"


def test_verification_supports_claim_grounded_in_evidence():
    from app.services.verification import verify_claims

    evidence = {
        "kb:real": {
            "kind": "knowledge",
            "title": "Database SOP",
            "text": "The connection pool size must not exceed 80 connections per service instance. "
            "Pool exhaustion causes request timeouts at the payment gateway.",
        }
    }
    claims = [
        {
            "id": "c1",
            "text": "Connection pool exhaustion causes request timeouts at the payment gateway.",
            "claim_type": "fact",
            "evidence_ids": ["kb:real"],
        }
    ]
    result = verify_claims(claims, evidence)
    assert result["claims"][0]["status"] == "supported"
    assert result["groundedness_rate"] is not None


def test_secret_redaction_strips_credentials():
    from app.services.redact import redact

    payload = {
        "authorization": "Bearer sk-live-secret",
        "nested": {"api_key": "AIzaSy-secret", "safe": "hello"},
        "token": "ghp_secret",
    }
    cleaned = redact(payload)
    assert cleaned["authorization"] != "Bearer sk-live-secret"
    assert cleaned["nested"]["api_key"] != "AIzaSy-secret"
    assert cleaned["token"] != "ghp_secret"
    assert cleaned["nested"]["safe"] == "hello"
