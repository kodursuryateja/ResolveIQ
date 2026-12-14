"""Stateful LangGraph workflow for ResolveIQ.

Graph shape (conditional edges marked *):

    START → interpret →* plan → knowledge → diagnose → analyze →*
        *→ replan → plan            (bounded, max settings.max_replans)
        *→ resolve → claims → verify →* propose_action →*
            *→ await_approval (interrupt) →* execute → report
                                        *→ rejected → report
                                        *→ request_changes →* resolve
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from ..config import settings
from ..db import session_scope
from ..models import Investigation
from ..services.events import TERMINAL_STATUSES, emit
from . import nodes as N

logger = logging.getLogger("resolveiq.graph")

# A LangGraph checkpointer wraps one sqlite3 connection, which is not safe to
# share between threads.  Give each worker thread its own connection (and its
# own compiled graph) to the same checkpoint file; SQLite WAL mode plus a busy
# timeout lets independent investigations checkpoint concurrently without
# corrupting shared state.  This replaces the Phase 3 global execution lock.
_local = threading.local()
_wal_lock = threading.Lock()
_wal_ready = False

# PostgreSQL checkpoints.  One pooled saver is shared by all worker threads:
# PostgreSQLSaver serialises writes internally and borrowing from a small pool
# lets Neon suspend/restart under us without leaving per-thread dead sockets.
# Kept separate from the SQLite thread-local saver so an existing local stack
# can continue to resume its SQLite checkpoints until it is migrated.
_pg_lock = threading.Lock()
_pg_pool = None
_pg_saver = None


def using_postgres_checkpoints() -> bool:
    """Whether LangGraph workflow state should live in PostgreSQL."""
    backend = (settings.checkpoint_backend or "auto").strip().lower()
    if backend in {"postgres", "postgresql", "pg"}:
        return True
    if backend in {"sqlite", "sqlite3"}:
        return False
    return settings.database_url.startswith(("postgresql", "postgres"))


def postgres_checkpoint_dsn() -> str:
    """Normalise the SQLAlchemy URL into a libpq/psycopg connection string."""
    dsn = settings.database_url.strip()
    dsn = re.sub(r"^postgres(?:ql)?\+[a-z0-9_]+://", "postgresql://", dsn, flags=re.IGNORECASE)
    if dsn.startswith("postgres://"):
        dsn = "postgresql://" + dsn[len("postgres://") :]
    return dsn


def _postgres_checkpointer():
    global _pg_pool, _pg_saver
    with _pg_lock:
        if _pg_saver is not None:
            return _pg_saver
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            conninfo=postgres_checkpoint_dsn(),
            min_size=1,
            max_size=max(1, int(settings.checkpoint_pool_size)),
            kwargs={
                "autocommit": True,
                # Required when the connection goes through a transaction pooler
                # such as Neon's pooled endpoint.
                "prepare_threshold": 0,
                "row_factory": dict_row,
                "connect_timeout": 15,
            },
            check=ConnectionPool.check_connection,
            max_idle=240,
            max_lifetime=1800,
            open=True,
        )
        _pg_pool = pool
        _pg_saver = PostgresSaver(pool)
        return _pg_saver


def setup_checkpoint_tables() -> None:
    """Create/upgrade LangGraph's PostgreSQL tables (idempotent)."""
    if not using_postgres_checkpoints():
        return
    saver = _postgres_checkpointer()
    with _pg_lock:
        saver.setup()
    logger.info("LangGraph checkpoints ready in PostgreSQL")


def close_checkpoint_pool() -> None:
    """Release the shared PostgreSQL checkpoint pool on shutdown."""
    global _pg_pool, _pg_saver
    with _pg_lock:
        pool, _pg_pool, _pg_saver = _pg_pool, None, None
    if pool is not None:
        try:
            pool.close()
        except Exception:  # noqa: BLE001 - best effort on shutdown
            logger.debug("could not close checkpoint pool", exc_info=True)


def _ensure_wal() -> None:
    """Switch the checkpoint database to WAL exactly once.

    Changing ``journal_mode`` needs an exclusive lock and fails if several new
    connections race to do it.  WAL is a persistent property of the file, so a
    single initialiser is enough; later connections only configure their own
    busy timeout.
    """
    global _wal_ready
    if _wal_ready:
        return
    with _wal_lock:
        if _wal_ready:
            return
        Path(settings.checkpoint_db).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(settings.checkpoint_db, timeout=settings.checkpoint_busy_timeout_ms / 1000)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        finally:
            conn.close()
        _wal_ready = True


def get_checkpointer():
    if using_postgres_checkpoints():
        return _postgres_checkpointer()
    checkpointer = getattr(_local, "checkpointer", None)
    if checkpointer is None:
        _ensure_wal()
        conn = sqlite3.connect(
            settings.checkpoint_db,
            check_same_thread=False,
            timeout=settings.checkpoint_busy_timeout_ms / 1000,
        )
        conn.execute(f"PRAGMA busy_timeout={int(settings.checkpoint_busy_timeout_ms)}")
        checkpointer = SqliteSaver(conn)
        _local.checkpointer = checkpointer
    return checkpointer


# --------------------------------------------------------------------------- #
# Conditional routers
# --------------------------------------------------------------------------- #
def _terminal(state: N.AgentState) -> bool:
    return state.get("status") in TERMINAL_STATUSES


def route_after_interpret(state: N.AgentState) -> str:
    if _terminal(state):
        return END
    interpretation = state.get("interpretation") or {}
    if interpretation.get("requires_clarification") and not state.get("clarification"):
        return END
    return "plan"


def route_after_analyze(state: N.AgentState) -> str:
    if _terminal(state):
        return END
    analysis = state.get("analysis") or {}
    if analysis.get("needs_more_evidence") and int(state.get("replans") or 0) < settings.max_replans:
        return "replan"
    return "resolve"


def route_after_verify(state: N.AgentState) -> str:
    if _terminal(state):
        return END
    return "propose_action"


def route_after_propose(state: N.AgentState) -> str:
    approval = state.get("approval") or {}
    if approval.get("required") is False:
        return "report"
    return "await_approval"


def route_after_approval(state: N.AgentState) -> str:
    decision = (state.get("decision") or {}).get("decision")
    if decision == "approve":
        return "execute"
    if decision == "request_changes":
        return "request_changes"
    return "rejected"


def route_after_change_request(state: N.AgentState) -> str:
    if state.get("status") == "awaiting_approval":
        return "report"
    return "resolve"


# --------------------------------------------------------------------------- #
# Non-agent bookkeeping node
# --------------------------------------------------------------------------- #
def replan_node(state: N.AgentState) -> dict:
    replans = int(state.get("replans") or 0) + 1
    analysis = state.get("analysis") or {}
    evidence_summary = [
        f"{h.get('id')}: {h.get('statement', '')[:120]}" for h in analysis.get("hypotheses", [])[:3]
    ]
    knowledge_titles = [k.get("citation", "") for k in (state.get("knowledge") or [])[:3]]
    with session_scope() as db:
        inv = db.get(Investigation, state["investigation_id"])
        if inv is not None:
            inv.replans = replans
            db.commit()
        emit(
            db,
            state["investigation_id"],
            type="replan",
            title=f"Replanning investigation (attempt {replans}/{settings.max_replans})",
            detail="; ".join(analysis.get("additional_investigation", [])[:3])
            or "Evidence was contradictory or insufficient; adjusting the investigation strategy.",
            level="warning",
            agent="Planning Agent",
            data={"replans": replans, "knowledge_considered": knowledge_titles},
        )
    return {
        "replans": replans,
        "plan_feedback": {
            "reason": "; ".join(analysis.get("contradictions", [])[:2])
            or "Evidence was insufficient to distinguish hypotheses.",
            "evidence_summary": evidence_summary,
            "knowledge_considered": knowledge_titles,
        },
        "status": "planning",
    }


def request_changes_node(state: N.AgentState) -> dict:
    """Approver asked for modifications: invalidate the approval and re-plan the action."""
    decision = state.get("decision") or {}
    note = (decision.get("modification_request") or decision.get("note") or "").strip()
    rounds = int(state.get("modification_rounds") or 0)
    with session_scope() as db:
        approval_id = (state.get("approval") or {}).get("approval_id")
        if approval_id:
            from ..models import Approval

            approval = db.get(Approval, approval_id)
            if approval is not None:
                approval.status = "changes_requested"
                approval.decision_note = note or "Modification requested"
                db.commit()
        emit(
            db,
            state["investigation_id"],
            type="approval_changes_requested",
            title="Approver requested modifications — approval invalidated",
            detail=note or "No note provided",
            level="warning",
            agent="Human-in-the-Loop Gate",
        )
    if rounds >= 1:
        emit(
            db,
            state["investigation_id"],
            type="status",
            title="Modification limit reached — a new investigation is required for further changes",
            level="warning",
        )
        return {"status": "awaiting_approval", "modification_rounds": rounds + 1}
    return {
        "resolution_feedback": note or "Reconsider the proposed action with lower risk.",
        "modification_rounds": rounds + 1,
        "status": "resolving",
    }


# --------------------------------------------------------------------------- #
# Graph
# --------------------------------------------------------------------------- #
def build_graph():
    builder = StateGraph(N.AgentState)

    builder.add_node("interpret", N.interpret_node)
    builder.add_node("plan", N.plan_node)
    builder.add_node("knowledge", N.knowledge_node)
    builder.add_node("diagnose", N.diagnose_node)
    builder.add_node("analyze", N.analyze_node)
    builder.add_node("replan", replan_node)
    builder.add_node("resolve", N.resolve_node)
    builder.add_node("claims", N.claims_node)
    builder.add_node("verify", N.verify_node)
    builder.add_node("propose_action", N.propose_action_node)
    builder.add_node("await_approval", N.await_approval_node)
    builder.add_node("request_changes", request_changes_node)
    builder.add_node("execute", N.execute_node)
    builder.add_node("rejected", N.rejected_node)
    builder.add_node("report", N.report_node)

    builder.add_edge(START, "interpret")
    builder.add_conditional_edges("interpret", route_after_interpret, {"plan": "plan", END: END})
    builder.add_edge("plan", "knowledge")
    builder.add_edge("knowledge", "diagnose")
    builder.add_edge("diagnose", "analyze")
    builder.add_conditional_edges(
        "analyze", route_after_analyze, {"replan": "replan", "resolve": "resolve", END: END}
    )
    builder.add_edge("replan", "plan")
    builder.add_edge("resolve", "claims")
    builder.add_edge("claims", "verify")
    builder.add_conditional_edges(
        "verify", route_after_verify, {"propose_action": "propose_action", END: END}
    )
    builder.add_conditional_edges(
        "propose_action",
        route_after_propose,
        {"await_approval": "await_approval", "report": "report"},
    )
    builder.add_conditional_edges(
        "await_approval",
        route_after_approval,
        {"execute": "execute", "rejected": "rejected", "request_changes": "request_changes"},
    )
    builder.add_conditional_edges(
        "request_changes",
        route_after_change_request,
        {"resolve": "resolve", "report": "report"},
    )
    builder.add_edge("execute", "report")
    builder.add_edge("rejected", "report")
    builder.add_edge("report", END)

    return builder.compile(checkpointer=get_checkpointer())


def get_graph():
    graph = getattr(_local, "graph", None)
    if graph is None:
        graph = build_graph()
        _local.graph = graph
    return graph


def close_thread_state() -> None:
    """Release this thread's checkpoint connection (used on graceful shutdown)."""
    if not using_postgres_checkpoints():
        checkpointer = getattr(_local, "checkpointer", None)
        conn = getattr(checkpointer, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - best effort on worker teardown
                logger.debug("could not close checkpoint connection", exc_info=True)
    for name in ("checkpointer", "graph"):
        if hasattr(_local, name):
            delattr(_local, name)
