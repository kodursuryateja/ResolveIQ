"""Workflow orchestration: start, resume, cancel and inspect investigations.

The graph runs in a worker thread (synchronous provider SDK, synchronous DB) so
the API stays responsive.  Progress is communicated exclusively through the
persisted event log, which the SSE endpoint tails.
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from langgraph.types import Command

from ..config import settings
from ..db import session_scope
from ..models import Investigation
from ..services.events import emit, persist_status
from ..services.access import record_transition, sync_workflow_lifecycle
from .graph import get_graph

logger = logging.getLogger("resolveiq.workflow")

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_running: set[str] = set()
_generations: dict[str, int] = {}
_peak_active = 0
# Bounded in-process worker pool.  Each worker thread owns its own LangGraph
# checkpointer (see agents/graph.py), so independent investigations can run at
# the same time.  A shared external queue is still required for multi-process
# horizontal scaling; this pool bounds concurrency inside one API process.
_executor: ThreadPoolExecutor | None = None
_executor_guard = threading.Lock()
LOCK_TIMEOUT_SECONDS = 20.0


def _lock_for(investigation_id: str) -> threading.Lock:
    with _locks_guard:
        if investigation_id not in _locks:
            _locks[investigation_id] = threading.Lock()
        return _locks[investigation_id]


def _next_generation(investigation_id: str) -> int:
    """Every start/resume supersedes any older thread still finishing."""
    with _locks_guard:
        generation = _generations.get(investigation_id, 0) + 1
        _generations[investigation_id] = generation
        return generation


def _is_current_generation(investigation_id: str, generation: int) -> bool:
    with _locks_guard:
        return _generations.get(investigation_id) == generation


def _acquire_lock(lock: threading.Lock) -> bool:
    """Wait briefly for the previous run to unwind its checkpoint.

    A resume request can legitimately arrive a few milliseconds before the
    paused worker thread has released the lock.  Waiting is correct; silently
    dropping the resume would leave the investigation stuck forever.
    """
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if lock.acquire(blocking=False):
            return True
        time.sleep(0.05)
    return False


def is_running(investigation_id: str) -> bool:
    return investigation_id in _running


def active_count() -> int:
    return len(_running)


def capacity() -> int:
    return max(1, int(settings.max_concurrent_workflows))


def peak_active_count() -> int:
    with _locks_guard:
        return _peak_active


def _executor_instance() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        with _executor_guard:
            if _executor is None:
                _executor = ThreadPoolExecutor(
                    max_workers=capacity(),
                    thread_name_prefix=settings.workflow_thread_prefix,
                )
    return _executor


def _submit(target, *args) -> None:
    """Queue a workflow run on the bounded worker pool."""
    _executor_instance().submit(target, *args)


def shutdown_worker_pool(wait: bool = False) -> None:
    """Stop accepting work and release each worker's checkpoint connection."""
    global _executor
    with _executor_guard:
        executor = _executor
        _executor = None
    if executor is not None:
        executor.shutdown(wait=wait, cancel_futures=not wait)


def _config(inv: Investigation) -> dict:
    return {
        "configurable": {"thread_id": inv.thread_id},
        "recursion_limit": settings.max_workflow_steps + 12,
    }


def _mark_running(investigation_id: str, running: bool) -> None:
    global _peak_active
    with _locks_guard:
        if running:
            _running.add(investigation_id)
            if len(_running) > _peak_active:
                _peak_active = len(_running)
        else:
            _running.discard(investigation_id)


def _finalize(investigation_id: str, status: str, message: str, level: str = "info",
              generation: int | None = None) -> None:
    with session_scope() as db:
        if generation is not None and not _is_current_generation(investigation_id, generation):
            # A newer resume superseded this run; its own finalizer owns the status.
            return
        inv = db.get(Investigation, investigation_id)
        if inv is None:
            return
        if status in {"failed", "cancelled", "completed", "partially_completed", "rejected"}:
            if not persist_status(db, inv, status):
                # An operator cancelled the request while this run was finishing.
                return
        elif status == "awaiting_clarification":
            if not persist_status(db, inv, "awaiting_clarification"):
                return
        if status in {"failed", "cancelled", "rejected"} and not inv.completed_at:
            inv.completed_at = datetime.now(timezone.utc)
        sync_workflow_lifecycle(inv, status, db)
        emit(db, investigation_id, type="workflow_end", title=message, level=level,
             data={"status": status})
        db.commit()


def _execute_graph(investigation_id: str, graph_input, resume: bool, generation: int) -> None:
    lock = _lock_for(investigation_id)
    if not _acquire_lock(lock):
        logger.error("workflow lock timeout for %s", investigation_id)
        _finalize(investigation_id, "failed", "Workflow could not acquire its execution lock.",
                  "error", generation)
        return
    _mark_running(investigation_id, True)
    try:
        with session_scope() as db:
            inv = db.get(Investigation, investigation_id)
            if inv is None:
                return
            config = _config(inv)
        graph = get_graph()
        result = graph.invoke(graph_input, config)
        status = (result or {}).get("status", "unknown")
        if status == "needs_clarification":
            _finalize(investigation_id, "awaiting_clarification",
                      "Workflow paused: clarification needed before investigation can continue.",
                      generation=generation)
        elif status == "awaiting_approval":
            _finalize(investigation_id, "awaiting_approval",
                      "Workflow paused at the human approval gate after collecting evidence.",
                      generation=generation)
        elif status in {"completed", "partially_completed", "failed", "cancelled", "rejected"}:
            _finalize(investigation_id, status, f"Workflow finished with status: {status}",
                      generation=generation)
        else:
            _finalize(investigation_id, status, f"Workflow stopped: {status}",
                      generation=generation)
    except Exception as exc:  # noqa: BLE001
        logger.exception("workflow crashed for %s", investigation_id)
        with session_scope() as db:
            inv = db.get(Investigation, investigation_id)
            if inv is not None and _is_current_generation(investigation_id, generation):
                inv.status = "failed"
                inv.error = {"message": str(exc)[:600], "stage": "workflow"}
                inv.completed_at = datetime.now(timezone.utc)
                sync_workflow_lifecycle(inv, "failed", db)
                emit(db, investigation_id, type="workflow_error",
                     title="Workflow failed", detail=str(exc)[:600], level="error",
                     agent="runtime")
                db.commit()
    finally:
        _mark_running(investigation_id, False)
        lock.release()


def start_investigation(investigation_id: str) -> None:
    with session_scope() as db:
        inv = db.get(Investigation, investigation_id)
        if inv is None:
            raise RuntimeError("Investigation not found")
        initial = {
            "investigation_id": inv.id,
            "request": inv.request,
            "business_context": inv.business_context,
            "provided_services": inv.provided_services or [],
            "status": "created",
            "replans": 0,
            "verification_rounds": 0,
            "modification_rounds": 0,
            "steps": 0,
            "errors": [],
            "agent_latencies": {},
            "knowledge": [],
            "tool_evidence": [],
            "fault_injection": {},
        }
        emit(db, inv.id, type="workflow_start", title="Investigation queued",
             detail="A stateful agent graph will now interpret, plan, retrieve, diagnose and verify.",
             agent="runtime")
        persist_status(db, inv, "created")
        if inv.lifecycle_status == "submitted":
            record_transition(
                db, inv, to_status="triaged", actor=None,
                note="Request accepted and triaged",
            )
            record_transition(
                db, inv, to_status="in_progress", actor=None,
                note="Agentic investigation started",
            )
        db.commit()

    _submit(
        _execute_graph,
        investigation_id,
        initial,
        False,
        _next_generation(investigation_id),
    )


def resume_after_approval(investigation_id: str, decision: dict) -> None:
    with session_scope() as db:
        inv = db.get(Investigation, investigation_id)
        if inv is None:
            raise RuntimeError("Investigation not found")
        if inv.status not in {"awaiting_approval", "approved"}:
            raise RuntimeError(f"Investigation is not awaiting approval (status={inv.status})")
        target = "approved" if decision.get("decision") == "approve" else "created"
        if not persist_status(db, inv, target):
            raise RuntimeError("Investigation was cancelled before the decision could be applied")
        if decision.get("decision") == "approve" and inv.lifecycle_status != "in_progress":
            record_transition(
                db, inv, to_status="in_progress", actor=None,
                note="Approval granted; execution resumed",
            )
        db.commit()
        emit(db, inv.id, type="approval_received",
             title=f"Approval decision recorded: {decision.get('decision')}",
             detail=decision.get("note"), agent="Human-in-the-Loop Gate",
             data={"decision": decision.get("decision")})
    _submit(
        _execute_graph,
        investigation_id,
        Command(resume=decision),
        True,
        _next_generation(investigation_id),
    )


def resume_after_clarification(investigation_id: str, clarification: str) -> None:
    with session_scope() as db:
        inv = db.get(Investigation, investigation_id)
        if inv is None:
            raise RuntimeError("Investigation not found")
        if inv.status not in {"awaiting_clarification", "needs_clarification"}:
            raise RuntimeError(f"Investigation is not awaiting clarification (status={inv.status})")
        config = _config(inv)
        if not persist_status(db, inv, "created"):
            raise RuntimeError("Investigation was cancelled before the clarification could be applied")
        db.commit()
        emit(db, inv.id, type="clarification_received",
             title="Clarification received — resuming investigation",
             detail=clarification[:600], agent="Human-in-the-Loop Gate")

    graph = get_graph()
    try:
        graph.update_state(config, {"clarification": clarification, "status": "created"},
                           as_node="interpret")
    except Exception as exc:  # noqa: BLE001
        logger.exception("failed to inject clarification")
        raise RuntimeError(f"Could not resume workflow: {exc}") from exc

    _submit(
        _execute_graph,
        investigation_id,
        None,
        True,
        _next_generation(investigation_id),
    )


def cancel(investigation_id: str) -> str:
    with session_scope() as db:
        inv = db.get(Investigation, investigation_id)
        if inv is None:
            raise RuntimeError("Investigation not found")
        if inv.status in {"completed", "partially_completed", "rejected", "cancelled"}:
            return inv.status
        inv.status = "cancelled"
        inv.completed_at = datetime.now(timezone.utc)
        emit(db, inv.id, type="cancelled", title="Investigation cancelled by operator",
             level="warning", agent="runtime")
        db.commit()
        return inv.status


def wait_for(investigation_id: str, timeout: float = 120.0, poll: float = 0.25) -> str | None:
    """Test helper: block until the worker thread releases the investigation."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        with session_scope() as db:
            inv = db.get(Investigation, investigation_id)
            status = inv.status if inv else None
        if status in {"completed", "partially_completed", "failed", "cancelled", "rejected",
                      "awaiting_approval", "awaiting_clarification", "needs_clarification"}:
            if not is_running(investigation_id):
                return status
        time.sleep(poll)
    return None
