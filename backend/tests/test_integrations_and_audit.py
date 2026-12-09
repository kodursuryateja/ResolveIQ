from __future__ import annotations


def _flatten_keys(value) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            keys.add(str(key).lower())
            keys |= _flatten_keys(child)
    elif isinstance(value, list):
        for child in value:
            keys |= _flatten_keys(child)
    return keys


def test_settings_response_never_leaks_secrets(client, tokens):
    response = client.get("/api/settings", headers=tokens["admin"])
    assert response.status_code == 200
    text = response.text.lower()
    assert "github_token" not in text
    assert "gemini_api_key" not in text
    assert "secret_key" not in text
    body = response.json()
    assert body["llm_configured"] is False
    assert body["live_network_enabled"] is False
    assert body["roles"] == ["customer", "admin", "responder", "approver", "vendor"]
    assert "critical" in body["risk_matrix"]


def test_tool_registry_is_allowlisted_and_has_no_credentials(client, tokens):
    response = client.get("/api/tools", headers=tokens["responder"])
    assert response.status_code == 200
    tools = {tool["name"]: tool for tool in response.json()["tools"]}
    assert {"check_service_health", "github_create_issue", "enterprise_knowledge_search"} <= set(tools)
    for tool in tools.values():
        assert "token" not in tool
        assert "api_key" not in tool
    # Only the remediation tool may have side effects, and it must require approval.
    assert tools["github_create_issue"]["requires_approval"] is True
    assert tools["check_service_health"]["requires_approval"] is False


def test_integration_status_is_honest_about_configuration(client, tokens):
    response = client.get("/api/integrations/status", headers=tokens["responder"])
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "deterministic-fallback"
    names = {item["name"] for item in body["integrations"]}
    assert names == {"gemini", "github", "http_health", "knowledge", "database"}
    gemini = next(item for item in body["integrations"] if item["name"] == "gemini")
    assert gemini["configured"] is False


def test_connectivity_check_runs_real_checks(client, tokens):
    response = client.post("/api/integrations/check", headers=tokens["responder"])
    assert response.status_code == 200
    for item in response.json()["integrations"]:
        assert item["status"] in {"live", "demo", "not_configured", "error", "not_checked"}
    gemini = next(i for i in response.json()["integrations"] if i["name"] == "gemini")
    assert gemini["status"] == "not_configured"
    database = next(i for i in response.json()["integrations"] if i["name"] == "database")
    assert database["status"] == "live"


def test_audit_access_control_and_contents(client, tokens):
    assert client.get("/api/audit", headers=tokens["customer"]).status_code == 403
    response = client.get("/api/audit?limit=50", headers=tokens["admin"])
    assert response.status_code == 200
    entries = response.json()
    assert entries
    for entry in entries:
        assert {"ts", "actor", "action", "outcome", "detail"} <= set(entry)
        assert "password" not in entry["detail"].lower()

    actions = client.get("/api/audit/actions", headers=tokens["admin"])
    assert actions.status_code == 200
    assert actions.json()["actions"], "audit action index should not be empty"
