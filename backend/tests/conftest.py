"""Pytest fixtures.

The environment is pointed at an isolated temporary data directory *before* the
application package is imported, so tests never touch the developer database,
Chroma index or LangGraph checkpoints.
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import pytest

TMP_DIR = Path(tempfile.mkdtemp(prefix="resolveiq-tests-"))

os.environ["RESOLVEIQ_DATA_DIR"] = str(TMP_DIR)
os.environ["DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'test.db').as_posix()}"
os.environ["CHROMA_DIR"] = str(TMP_DIR / "chroma")
os.environ["CHECKPOINT_DB"] = str(TMP_DIR / "checkpoints.sqlite")
os.environ["GEMINI_API_KEY"] = ""
os.environ["ALLOW_DETERMINISTIC_FALLBACK"] = "true"
os.environ["ENABLE_LIVE_NETWORK"] = "false"
os.environ["SEED_DEMO_USERS"] = "true"
os.environ["RATE_LIMIT_PER_MINUTE"] = "10000"
os.environ["LOG_LEVEL"] = "WARNING"

PASSWORD = "ResolveIQ!2026"
DEMO_EMAILS = {
    "admin": "admin@resolveiq.demo",
    "approver": "approver@resolveiq.demo",
    "responder": "responder@resolveiq.demo",
    "customer": "customer@resolveiq.demo",
    "vendor": "vendor@resolveiq.demo",
    "contoso_admin": "admin@contoso.demo",
    "contoso_customer": "customer@contoso.demo",
}


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def tokens(client):
    out: dict[str, dict[str, str]] = {}
    for role, email in DEMO_EMAILS.items():
        response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert response.status_code == 200, response.text
        out[role] = {"Authorization": f"Bearer {response.json()['access_token']}"}
    return out


def wait_for(
    client,
    investigation_id: str,
    headers: dict[str, str],
    statuses: set[str],
    timeout: float = 90.0,
) -> dict:
    deadline = time.time() + timeout
    latest: dict = {}
    while time.time() < deadline:
        response = client.get(f"/api/investigations/{investigation_id}", headers=headers)
        assert response.status_code == 200, response.text
        latest = response.json()
        if latest["status"] in statuses:
            return latest
        time.sleep(0.25)
    raise AssertionError(f"timeout waiting for {statuses}; last status={latest.get('status')}")
