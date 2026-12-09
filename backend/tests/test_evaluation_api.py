from __future__ import annotations

import time


def test_dataset_contract(client, tokens):
    response = client.get("/api/evaluations/dataset", headers=tokens["responder"])
    assert response.status_code == 200
    body = response.json()
    assert body["version"]
    assert body["count"] >= 12
    kinds = {case["kind"] for case in body["cases"]}
    assert kinds == {"workflow", "unit"}
    categories = {case["category"] for case in body["cases"]}
    assert {"successful_investigation", "ambiguous_request", "approval_rejection", "security"} <= categories


def test_unit_only_evaluation_reports_real_metrics_and_honest_nulls(client, tokens):
    started = client.post("/api/evaluations/run?include_workflow=false", headers=tokens["responder"])
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]

    deadline = time.time() + 180
    run: dict = {}
    while time.time() < deadline:
        response = client.get(f"/api/evaluations/runs/{run_id}", headers=tokens["responder"])
        assert response.status_code == 200, response.text
        run = response.json()
        if run["status"] != "running":
            break
        time.sleep(0.5)

    assert run.get("status") == "completed", run
    summary = run["summary"]
    assert summary["cases"] >= 6
    assert summary["cases_passed"] >= 6
    assert summary["pass_rate"] is not None

    # No reports were produced by unit-only cases: the groundedness metric must be
    # unavailable (null), never a fabricated number.
    assert summary["denominators"]["reports"] == 0
    assert summary["groundedness_rate"] is None
    assert summary["citation_validity_rate"] is None

    results = run["results"]
    assert len(results) == summary["cases"]
    unit_categories = {r["category"] for r in results}
    assert {"invalid_citation", "hallucinated_claim", "contradictory_evidence", "duplicate_execution", "security"} <= unit_categories
    for result in results:
        assert result["checks"], f"case {result['case_id']} has no assertions"
        assert result["actual"].get("skipped") is None
    assert all(r["passed"] for r in results), [r["case_id"] for r in results if not r["passed"]]


def test_latest_evaluation_endpoint(client, tokens):
    response = client.get("/api/evaluations/latest", headers=tokens["responder"])
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is True
    assert body["summary"]["cases"] >= 6
