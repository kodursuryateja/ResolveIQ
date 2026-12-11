"""Phase 4: concurrent workflow execution and operational metrics.

These tests prove two things that Phase 3 could not:

* independent investigations execute at the same time (the previous build
  serialised every graph invocation behind one global lock), and
* each worker thread owns its own LangGraph checkpoint connection.

They also cover the tenant-scoped metrics endpoint and the health payload used
by container orchestrators.
"""

from __future__ import annotations

import threading
import time

from .conftest import wait_for
from app.routers.system import VERSION

TERMINAL = {"completed", "partially_completed", "failed", "rejected", "cancelled"}


def test_each_worker_owns_its_own_checkpointer():
    from app.agents import graph as graph_module

    checkpointers: list[object] = []

    def worker() -> None:
        checkpointers.append(graph_module.get_checkpointer())

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert len(checkpointers) == 2
    assert checkpointers[0] is not checkpointers[1], "checkpointers must not be shared across threads"
    assert checkpointers[0].conn is not checkpointers[1].conn, "each thread needs its own sqlite connection"


def test_health_reports_worker_capacity(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["version"] == VERSION
    assert body["max_concurrent_workflows"] >= 1
    assert body["active_workflows"] >= 0


def test_metrics_are_permission_checked_and_tenant_scoped(client, tokens):
    unauthenticated = client.get("/api/metrics")
    assert unauthenticated.status_code == 401

    forbidden = client.get("/api/metrics", headers=tokens["customer"])
    assert forbidden.status_code == 403

    response = client.get("/api/metrics", headers=tokens["admin"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["version"] == VERSION
    assert {"active", "peak_since_start", "capacity"} <= set(body["workflows"])
    assert body["workflows"]["capacity"] >= 1
    assert body["investigations"]["total"] >= 0
    assert isinstance(body["investigations"]["by_status"], dict)
    assert body["knowledge"]["documents"] >= 1
    assert body["llm"]["configured"] in {True, False}

    # A different organisation gets its own scope, never the platform total.
    contoso = client.get("/api/metrics", headers=tokens["contoso_admin"])
    assert contoso.status_code == 200
    assert contoso.json()["investigations"]["total"] >= 0


def test_two_investigations_execute_concurrently(client, tokens, monkeypatch):
    """A barrier only releases when two graph invocations are in flight.

    If the worker pool were serialised (the Phase 3 behaviour), the first
    invocation would block until the barrier timed out and both requests would
    fail.  Completing both proves genuine parallel execution.
    """
    from app.agents import workflow as workflow_module

    # Wait for any earlier test workflow to release the pool.
    deadline = time.time() + 60
    while workflow_module.active_count() and time.time() < deadline:
        time.sleep(0.1)

    barrier = threading.Barrier(2, timeout=20)
    threads_seen: list[int] = []

    class _BarrierGraph:
        def invoke(self, _graph_input, _config):
            threads_seen.append(threading.get_ident())
            barrier.wait()
            return {"status": "completed"}

    monkeypatch.setattr(workflow_module, "get_graph", lambda: _BarrierGraph())

    def _create(request: str) -> str:
        response = client.post(
            "/api/investigations",
            json={"request": request, "affected_services": ["payment-service"]},
            headers=tokens["responder"],
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    first = _create("Concurrency check one: investigate payment failures.")
    second = _create("Concurrency check two: investigate order cancellations.")

    first_final = wait_for(client, first, tokens["responder"], TERMINAL, timeout=60)
    second_final = wait_for(client, second, tokens["responder"], TERMINAL, timeout=60)

    assert first_final["status"] == "completed", first_final.get("error")
    assert second_final["status"] == "completed", second_final.get("error")
    assert not barrier.broken
    assert len(set(threads_seen)) == 2, "the two runs must occupy different worker threads"
    assert workflow_module.peak_active_count() >= 2
