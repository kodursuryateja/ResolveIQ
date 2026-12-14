"""LangGraph node implementations — the runtime agents of ResolveIQ.

Every node:
* writes real timeline events (no frontend simulation),
* persists its structured output,
* is wrapped by timing/error/cancellation guards,
* never trusts model-generated evidence ids, permissions or approvals.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.errors import GraphBubbleUp
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..config import settings
from ..db import session_scope
from ..models import Approval, ExecutionRecord, Investigation, ToolInvocation, User
from ..services.access import notify, notify_org_roles
from ..services.events import emit, persist_status, set_status
from ..services.redact import redact
from ..services.verification import build_evidence_index, revise_claims, verify_claims
from ..tools import ToolContext, registry
from ..tools.health import assert_safe_url
from . import fallback
from .llm import LLMClient, LLMError, LLMNotConfigured
from .prompts import (
    BASE_RULES,
    analysis_prompt,
    claims_prompt,
    interpret_prompt,
    plan_prompt,
    report_prompt,
    resolution_prompt,
)
from .schemas import (
    Analysis,
    ClaimSet,
    Interpretation,
    Plan,
    ReportNarrative,
    Resolution,
)

logger = logging.getLogger("resolveiq.agents")

MAX_TOOL_CALLS = 5

DIAGNOSTIC_TOOLS = {
    "check_service_health",
    "github_repository_info",
    "github_search_issues",
    "github_recent_commits",
    "github_workflow_runs",
}


class AgentState(TypedDict, total=False):
    investigation_id: str
    request: str
    business_context: str | None
    provided_services: list[str]
    clarification: str | None
    interpretation: dict
    plan: dict
    knowledge: list[dict]
    tool_evidence: list[dict]
    analysis: dict
    resolution: dict
    claims: list[dict]
    verification: dict
    approval: dict
    decision: dict
    execution: dict
    report: dict
    replans: int
    verification_rounds: int
    modification_rounds: int
    steps: int
    status: str
    mode: str
    errors: list[dict]
    plan_feedback: dict
    resolution_feedback: str | None
    fault_injection: dict[str, str]
    agent_latencies: dict[str, int]


# --------------------------------------------------------------------------- #
# Runtime helpers
# --------------------------------------------------------------------------- #
class Runtime:
    def __init__(self, investigation_id: str, fault_injection: dict[str, str] | None = None) -> None:
        self.investigation_id = investigation_id
        self.fault_injection = fault_injection or {}
        self.llm = LLMClient()
        self.started = time.perf_counter()

    @contextmanager
    def db(self):
        with session_scope() as session:
            yield session

    def prime_budget(self, inv: Investigation) -> None:
        """Carry already-consumed budget across workflow resumes."""
        self.llm.stats.calls = int(inv.llm_calls or 0)
        self.llm.stats.prompt_tokens = 0
        self.llm.stats.completion_tokens = int(inv.tokens_used or 0)

    def sync_usage(self, db, inv: Investigation) -> None:
        inv.llm_calls = int(self.llm.stats.calls)
        inv.tokens_used = int(self.llm.stats.total_tokens) or int(inv.tokens_used or 0)
        db.commit()

    def tool_context(self, db) -> ToolContext:
        return ToolContext(
            db=db,
            investigation_id=self.investigation_id,
            fault_injection=self.fault_injection,
        )


def _get_inv(db, investigation_id: str) -> Investigation:
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise RuntimeError(f"Investigation {investigation_id} no longer exists")
    return inv


def _cancelled(inv: Investigation) -> bool:
    return inv.status == "cancelled"


def _call_llm(
    rt: Runtime,
    db,
    inv: Investigation,
    *,
    system: str,
    prompt: str,
    schema,
    fallback_fn,
    temperature: float | None = None,
):
    """Structured model call with honest degradation.

    Returns (object, mode_used).  On provider failure the deterministic fallback
    is used only if explicitly permitted, and the run is re-labelled
    ``deterministic`` so no artefact can be mistaken for model output.
    """
    rt.prime_budget(inv)
    if rt.llm.configured:
        try:
            obj = rt.llm.generate_json(system=system, prompt=prompt, schema=schema, temperature=temperature)
            rt.sync_usage(db, inv)
            return obj, "live"
        except LLMError as exc:
            rt.sync_usage(db, inv)
            if not settings.allow_deterministic_fallback:
                raise
            emit(
                db,
                inv.id,
                type="degraded",
                title="Model unavailable — using deterministic reasoning fallback",
                detail=str(exc),
                level="warning",
                agent="runtime",
            )
            inv.mode = "deterministic"
            db.commit()
            return fallback_fn(), "deterministic"
    if not settings.allow_deterministic_fallback:
        raise LLMNotConfigured(
            "No Gemini API key configured and deterministic fallback is disabled. "
            "Set GEMINI_API_KEY in backend/.env."
        )
    obj = fallback_fn()
    rt.sync_usage(db, inv)
    return obj, "deterministic"


def _evidence_ids(state: AgentState) -> set[str]:
    ids = {k["evidence_id"] for k in state.get("knowledge", [])}
    ids |= {t["evidence_id"] for t in state.get("tool_evidence", [])}
    return ids


def _citation_for(state: AgentState, evidence_id: str) -> dict | None:
    for k in state.get("knowledge", []):
        if k["evidence_id"] == evidence_id:
            return {"evidence_id": evidence_id, "label": k.get("citation"), "kind": "knowledge",
                    "title": k.get("document_title"), "score": k.get("score")}
    for t in state.get("tool_evidence", []):
        if t["evidence_id"] == evidence_id:
            return {"evidence_id": evidence_id, "label": f"{t['tool_name']} ({t['status']})", "kind": "tool",
                    "title": t["tool_name"], "is_demo": t.get("is_demo", False)}
    return None


def _strip_invalid_refs(payload: dict, valid_ids: set[str], field: str = "supporting_evidence_ids") -> list[str]:
    dropped: list[str] = []
    for h in payload.get("hypotheses", []):
        kept = []
        for eid in h.get(field, []) or []:
            if eid in valid_ids:
                kept.append(eid)
            else:
                dropped.append(eid)
        h[field] = kept
        kept_c = []
        for eid in h.get("contradicting_evidence_ids", []) or []:
            if eid in valid_ids:
                kept_c.append(eid)
            else:
                dropped.append(eid)
        h["contradicting_evidence_ids"] = kept_c
    return sorted(set(dropped))


def _hash_params(params: dict) -> str:
    canonical = json.dumps(params, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


# --------------------------------------------------------------------------- #
# Node decorator: timing, events, cancellation, structured failure
# --------------------------------------------------------------------------- #
def agent_node(name: str, agent: str):
    def decorator(fn):
        def wrapper(state: AgentState) -> dict:
            started = time.perf_counter()
            inv_id = state["investigation_id"]
            rt = Runtime(inv_id, state.get("fault_injection"))
            try:
                with rt.db() as db:
                    inv = _get_inv(db, inv_id)
                    if _cancelled(inv):
                        emit(db, inv_id, type="cancelled", title="Workflow cancelled by operator",
                             agent=agent, level="warning")
                        return {"status": "cancelled"}
                    inv.steps = int(inv.steps or 0) + 1
                    if inv.steps > settings.max_workflow_steps:
                        emit(db, inv_id, type="budget", title="Workflow step budget exhausted",
                             detail=f"Stopped after {settings.max_workflow_steps} steps to prevent an unbounded loop.",
                             agent=agent, level="error")
                        inv.error = {"message": "Workflow step budget exhausted", "stage": name}
                        persist_status(db, inv, "failed")
                        db.commit()
                        return {"status": "failed", "errors": state.get("errors", []) + [
                            {"stage": name, "message": "Workflow step budget exhausted"}]}
                    emit(db, inv_id, type="node_start", title=f"{agent} started", agent=agent,
                         detail=name, data={"node": name})
                    db.commit()

                update = fn(state) or {}

                elapsed = int((time.perf_counter() - started) * 1000)
                latencies = dict(state.get("agent_latencies") or {})
                latencies[name] = latencies.get(name, 0) + elapsed
                update["agent_latencies"] = latencies
                with rt.db() as db:
                    emit(db, inv_id, type="node_end", title=f"{agent} finished",
                         agent=agent, detail=name, data={"node": name, "duration_ms": elapsed})
                return update
            except GraphBubbleUp:
                # LangGraph control-flow signals (interrupt) must not be swallowed.
                raise
            except Exception as exc:  # noqa: BLE001
                logger.exception("node %s failed", name)
                message = str(exc)[:600]
                with rt.db() as db:
                    inv = db.get(Investigation, inv_id)
                    if inv is not None:
                        emit(db, inv_id, type="node_error", title=f"{agent} failed",
                             detail=message, agent=agent, level="error", data={"node": name})
                        inv.error = {"message": message, "stage": name,
                                     "at": datetime.now(timezone.utc).isoformat()}
                        persist_status(db, inv, "failed")
                        db.commit()
                return {
                    "status": "failed",
                    "errors": state.get("errors", []) + [{"stage": name, "message": message}],
                }

        wrapper.__name__ = f"{name}_node"
        return wrapper

    return decorator


# --------------------------------------------------------------------------- #
# Agent 1 — Business interpretation
# --------------------------------------------------------------------------- #
@agent_node("interpret", "Business Interpretation Agent")
def interpret_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        set_status(db, inv, "interpreting", title="Interpreting the business request")

        prompt = interpret_prompt(
            state["request"], state.get("business_context"), state.get("provided_services") or [],
            [state["clarification"]] if state.get("clarification") else None,
        )
        result, mode = _call_llm(
            rt, db, inv, system=BASE_RULES, prompt=prompt, schema=Interpretation,
            fallback_fn=lambda: fallback.interpret(
                state["request"], state.get("business_context"),
                state.get("provided_services") or [], state.get("clarification"),
            ),
            temperature=0.1,
        )
        payload = result.model_dump()
        payload["mode"] = mode
        payload["clarification_applied"] = bool(state.get("clarification"))

        inv.interpretation = payload
        inv.title = payload["title"][:220]
        inv.severity = payload["severity"]
        inv.incident_type = payload["incident_type"]
        inv.affected_services = payload["affected_services"]
        inv.business_objective = payload["business_objective"]
        inv.business_impact = payload["business_impact"]
        inv.mode = mode
        db.commit()

        emit(
            db, inv_id, type="decision",
            title=f"Classified as {payload['incident_type'].replace('_', ' ')} · {payload['severity'].upper()}",
            agent="Business Interpretation Agent",
            detail=payload["severity_rationale"],
            data={
                "affected_services": payload["affected_services"],
                "business_objective": payload["business_objective"],
                "missing_information": payload["missing_information"],
                "mode": mode,
            },
        )

        needs_clarification = bool(payload.get("requires_clarification")) and not state.get("clarification")
        if needs_clarification:
            persist_status(db, inv, "needs_clarification")
            db.commit()
            question = payload.get("clarification_question") or (
                "Add the specific service, symptom or business impact so the investigation can proceed."
            )
            notify(
                db,
                user_id=inv.created_by,
                org_id=inv.org_id,
                title=f"Clarification required · {inv.incident_key}",
                body=question,
                type="clarification_required",
                link=f"/investigations/{inv_id}",
                request_id=inv.incident_key,
                request_title=inv.title,
            )
            if inv.assigned_to and inv.assigned_to != inv.created_by:
                notify(
                    db,
                    user_id=inv.assigned_to,
                    org_id=inv.org_id,
                    title=f"Customer clarification requested · {inv.incident_key}",
                    body=question,
                    type="clarification_required",
                    link=f"/investigations/{inv_id}",
                    request_id=inv.incident_key,
                    request_title=inv.title,
                )
            emit(
                db, inv_id, type="clarification_required",
                title="Clarification required before investigation",
                detail=question,
                level="warning",
                agent="Business Interpretation Agent",
                data={"question": question},
            )
            return {"interpretation": payload, "status": "needs_clarification", "mode": mode}

        return {"interpretation": payload, "status": "created", "mode": mode}


# --------------------------------------------------------------------------- #
# Agent 2 — Planning
# --------------------------------------------------------------------------- #
@agent_node("plan", "Planning Agent")
def plan_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        set_status(db, inv, "planning", title="Building the investigation plan")
        feedback = state.get("plan_feedback")
        tools = [t for t in registry.describe() if not t["requires_approval"]]
        prompt = plan_prompt(state.get("interpretation", {}), tools, feedback, state.get("clarification"))
        result, mode = _call_llm(
            rt, db, inv, system=BASE_RULES, prompt=prompt, schema=Plan,
            fallback_fn=lambda: fallback.plan(state.get("interpretation", {}), feedback),
            temperature=0.2,
        )
        plan = result.model_dump()
        for task in plan["tasks"]:
            task["status"] = "pending"
            task["tools"] = [t for t in task.get("tools", []) if t in registry.names()]
        plan["replanned"] = bool(feedback)
        plan["replan_reason"] = (feedback or {}).get("reason")

        inv.plan = plan["tasks"]
        db.commit()
        emit(
            db, inv_id, type="plan_created",
            title=f"Investigation plan created · {len(plan['tasks'])} tasks",
            agent="Planning Agent",
            detail=plan["rationale"],
            data={"strategy": plan["strategy"], "tasks": plan["tasks"],
                  "replanned": plan["replanned"], "replan_reason": plan["replan_reason"]},
        )
        return {"plan": plan, "status": "planning"}


# --------------------------------------------------------------------------- #
# Agent 3 — Enterprise knowledge
# --------------------------------------------------------------------------- #
@agent_node("knowledge", "Enterprise Knowledge Agent")
def knowledge_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    interpretation = state.get("interpretation", {})
    queries: list[str] = []
    for task in (state.get("plan") or {}).get("tasks", []):
        if task.get("knowledge_query"):
            queries.append(task["knowledge_query"])
    symptom_query = " ".join(
        [interpretation.get("incident_type", "").replace("_", " ")]
        + interpretation.get("key_symptoms", [])[:2]
        + interpretation.get("affected_services", [])[:2]
        + ["runbook remediation"]
    )
    queries.append(symptom_query)
    queries = list(dict.fromkeys(q for q in queries if q))[:3]

    collected: list[dict] = []
    seen: set[str] = set()
    failures = 0
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        set_status(db, inv, "investigating", title="Retrieving enterprise knowledge")
        ctx = rt.tool_context(db)
        for q in queries:
            result = registry.execute(
                "enterprise_knowledge_search", {"query": q, "top_k": settings.retrieval_top_k},
                ctx, phase="knowledge",
            )
            if not result.ok:
                failures += 1
                emit(db, inv_id, type="tool_error", title="Knowledge retrieval failed",
                     detail=result.error, agent="Enterprise Knowledge Agent", level="warning",
                     data={"tool": "enterprise_knowledge_search", "query": q})
                continue
            hits = result.output.get("hits", [])
            for hit in hits:
                if hit["chunk_id"] in seen:
                    continue
                seen.add(hit["chunk_id"])
                collected.append(
                    {
                        "evidence_id": f"kb:{hit['chunk_id']}",
                        "chunk_id": hit["chunk_id"],
                        "document_id": hit["document_id"],
                        "document_title": hit["document_title"],
                        "category": hit["category"],
                        "chunk_index": hit["chunk_index"],
                        "text": hit["text"],
                        "score": hit["score"],
                        "citation": hit["citation"],
                        "is_fictional": hit["is_fictional"],
                        "injection_suspected": hit.get("injection_suspected", False),
                    }
                )
            emit(
                db, inv_id, type="retrieval",
                title=f"Retrieved {len(hits)} knowledge chunks",
                detail="; ".join(h["citation"] for h in hits[:3]) or "no relevant section above threshold",
                agent="Enterprise Knowledge Agent",
                data={"query": q, "citations": [h["citation"] for h in hits],
                      "scores": [h["score"] for h in hits],
                      "backend": result.output.get("backend")},
            )
            if not hits:
                emit(db, inv_id, type="knowledge_gap", title="No matching enterprise documentation",
                     detail=f"Query produced no chunk above the relevance threshold: {q}",
                     agent="Enterprise Knowledge Agent", level="warning")

        collected.sort(key=lambda k: k["score"], reverse=True)
        collected = collected[:10]
        for item in collected:
            if item.get("injection_suspected"):
                emit(db, inv_id, type="security", level="warning",
                     title="Instruction-like content detected in a retrieved document",
                     detail=f"{item['citation']} contains text resembling prompt injection; it was treated strictly as data.",
                     agent="Enterprise Knowledge Agent",
                     data={"evidence_id": item["evidence_id"]})

        inv.knowledge = collected
        db.commit()
        emit(db, inv_id, type="evidence", title=f"{len(collected)} knowledge citations retained",
             agent="Enterprise Knowledge Agent",
             data={"evidence_ids": [k["evidence_id"] for k in collected]},
             level="info" if collected else "warning")
        update = {"knowledge": collected, "status": "investigating"}
        if failures and not collected:
            errors = list(state.get("errors") or [])
            errors.append({"stage": "knowledge", "message": "Knowledge retrieval unavailable"})
            update["errors"] = errors
        return update


# --------------------------------------------------------------------------- #
# Agent 4 — Diagnostics / external tools
# --------------------------------------------------------------------------- #
def _build_diagnostic_calls(state: AgentState) -> list[tuple[str, dict]]:
    interpretation = state.get("interpretation", {})
    planned: list[str] = []
    for task in (state.get("plan") or {}).get("tasks", []):
        for tool in task.get("tools", []):
            if tool in DIAGNOSTIC_TOOLS:
                planned.append(tool)
    if "check_service_health" not in planned:
        planned.append("check_service_health")
    planned = list(dict.fromkeys(planned))[:MAX_TOOL_CALLS]

    keywords = " ".join(
        [interpretation.get("incident_type", "").replace("_", " ")]
        + interpretation.get("key_symptoms", [])[:2]
        + interpretation.get("affected_services", [])[:2]
    ).strip()[:120]

    calls: list[tuple[str, dict]] = []
    for tool in planned:
        if tool == "check_service_health":
            calls.append((tool, {"url": settings.default_probe_url, "method": "GET"}))
        elif tool == "github_search_issues":
            calls.append((tool, {"query": keywords or "incident", "limit": 5}))
        elif tool == "github_recent_commits":
            calls.append((tool, {"limit": 5}))
        elif tool == "github_repository_info":
            calls.append((tool, {}))
        elif tool == "github_workflow_runs":
            calls.append((tool, {"limit": 3}))
    return calls


@agent_node("diagnose", "Diagnostic & Tool Agent")
def diagnose_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    calls = _build_diagnostic_calls(state)
    evidence = list(state.get("tool_evidence") or [])
    failures = 0

    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        ctx = rt.tool_context(db)
        emit(db, inv_id, type="tool_plan",
             title=f"Selected {len(calls)} diagnostic tool call(s)",
             detail=", ".join(name for name, _ in calls),
             agent="Diagnostic & Tool Agent",
             data={"calls": [{"tool": n, "args": a} for n, a in calls]})

        for name, args in calls:
            emit(db, inv_id, type="tool_call", title=f"Calling {name}", agent="Diagnostic & Tool Agent",
                 data={"tool": name, "args": redact(args)})
            result = registry.execute(name, args, ctx, phase="diagnostic")
            evidence_id = f"tool:{result.invocation_id}" if result.invocation_id else f"tool:{name}:{len(evidence)}"
            entry = {
                "evidence_id": evidence_id,
                "tool_name": name,
                "args": redact(args),
                "status": result.status,
                "output": result.output,
                "is_demo": result.is_demo,
                "latency_ms": result.latency_ms,
                "attempts": result.attempts,
                "error": result.error,
            }
            if result.ok:
                emit(db, inv_id, type="tool_result",
                     title=f"{name} succeeded in {result.latency_ms}ms" + (" (demo adapter)" if result.is_demo else ""),
                     agent="Diagnostic & Tool Agent",
                     detail=("FICTIONAL DEMO DATA returned by the demo adapter." if result.is_demo else None),
                     data={"tool": name, "status": result.status, "is_demo": result.is_demo,
                           "latency_ms": result.latency_ms, "attempts": result.attempts,
                           "evidence_id": evidence_id, "output_excerpt": json.dumps(result.output, default=str)[:700]})
                evidence.append(entry)
            else:
                failures += 1
                emit(db, inv_id, type="tool_error",
                     title=f"{name} failed after {result.attempts} attempt(s)",
                     detail=result.error, agent="Diagnostic & Tool Agent", level="warning",
                     data={"tool": name, "status": result.status, "evidence_id": evidence_id})
                evidence.append(entry)
                # Recovery: degrade gracefully, preserve what we have.
                emit(db, inv_id, type="recovery",
                     title="Continuing with partial evidence (graceful degradation)",
                     agent="Diagnostic & Tool Agent", level="warning",
                     detail="The workflow preserved collected evidence and continued without this diagnostic.")

        inv.tool_evidence = evidence
        db.commit()
        update: dict[str, Any] = {"tool_evidence": evidence, "status": "investigating"}
        if failures:
            update["errors"] = list(state.get("errors") or []) + [
                {"stage": "diagnose", "message": f"{failures} diagnostic tool call(s) failed"}
            ]
        return update


# --------------------------------------------------------------------------- #
# Agent 5 — Root-cause analysis
# --------------------------------------------------------------------------- #
@agent_node("analyze", "Root Cause Analysis Agent")
def analyze_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        set_status(db, inv, "analyzing", title="Correlating evidence and ranking hypotheses")
        prompt = analysis_prompt(
            state.get("interpretation", {}), state.get("knowledge", []), state.get("tool_evidence", [])
        )
        result, mode = _call_llm(
            rt, db, inv, system=BASE_RULES, prompt=prompt, schema=Analysis,
            fallback_fn=lambda: fallback.analyze(
                state.get("interpretation", {}), state.get("knowledge", []),
                state.get("tool_evidence", []), bool(state.get("replans")),
            ),
            temperature=0.2,
        )
        payload = result.model_dump()
        valid = _evidence_ids(state)
        dropped = _strip_invalid_refs(payload, valid)
        payload["invalid_evidence_refs"] = dropped
        if dropped:
            emit(db, inv_id, type="verification_warning",
                 title="Discarded fabricated evidence references",
                 detail=f"The analysis referenced {len(dropped)} evidence id(s) that do not exist: {', '.join(dropped[:5])}",
                 agent="Verification Guard", level="warning")
        payload["mode"] = mode

        inv.hypotheses = payload["hypotheses"]
        db.commit()
        for h in payload["hypotheses"]:
            emit(db, inv_id, type="hypothesis",
                 title=f"Hypothesis {h['id']}: {h['statement'][:120]}",
                 agent="Root Cause Analysis Agent",
                 detail="Supporting evidence: " + (", ".join(h.get("supporting_evidence_ids") or []) or "none"),
                 data={"hypothesis": h, "primary": h["id"] == payload.get("primary_hypothesis_id")})
        if not payload.get("evidence_sufficient"):
            emit(db, inv_id, type="uncertainty", level="warning",
                 title="Evidence is insufficient for a confirmed root cause",
                 detail="; ".join(payload.get("additional_investigation", [])[:3]) or None,
                 agent="Root Cause Analysis Agent")

        return {"analysis": payload, "status": "analyzing"}


# --------------------------------------------------------------------------- #
# Agent 6 — Resolution
# --------------------------------------------------------------------------- #
@agent_node("resolve", "Resolution Agent")
def resolve_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        set_status(db, inv, "resolving", title="Drafting the remediation plan")
        feedback = state.get("resolution_feedback")
        prompt = resolution_prompt(
            state.get("interpretation", {}), state.get("analysis", {}), state.get("knowledge", [])
        )
        if feedback:
            prompt += f"\n\nOPERATOR FEEDBACK ON THE PREVIOUS PROPOSAL (apply it):\n{feedback[:800]}"
        result, mode = _call_llm(
            rt, db, inv, system=BASE_RULES, prompt=prompt, schema=Resolution,
            fallback_fn=lambda: fallback.resolution(
                state.get("interpretation", {}), state.get("analysis", {}),
                state.get("knowledge", []), feedback,
            ),
            temperature=0.2,
        )
        payload = result.model_dump()

        # Deterministic safety clamp — never trust the model for authorisation.
        analysis = state.get("analysis", {})
        applicable_ids = set((state.get("interpretation") or {}).get("affected_services", []))
        action = payload.get("proposed_action")
        if action:
            if action.get("action_type") not in {"create_github_issue", "recheck_service_health"}:
                emit(db, inv_id, type="security", level="warning",
                     title="Rejected a non-allowlisted action proposed by the model",
                     detail=f"action_type={action.get('action_type')}", agent="Resolution Guard")
                action = None
            elif action["action_type"] == "recheck_service_health":
                try:
                    assert_safe_url(action.get("target", ""))
                except Exception as exc:
                    emit(db, inv_id, type="security", level="warning",
                         title="Rejected an outbound target outside the allowlist",
                         detail=str(exc)[:300], agent="Resolution Guard")
                    action = None
            elif action["action_type"] == "create_github_issue":
                if action.get("risk") in {"high", "critical"}:
                    action["risk"] = "medium"
        if not analysis.get("evidence_sufficient") and action and action["action_type"] == "create_github_issue":
            emit(db, inv_id, type="security", level="warning",
                 title="Downgraded remediation action: evidence is insufficient for a write",
                 detail="Proposed action replaced with a read-only health recheck.",
                 agent="Resolution Guard")
            action = {
                "action_type": "recheck_service_health",
                "title": "Re-run external health probe",
                "target": settings.default_probe_url,
                "body": "Evidence was insufficient to justify a remediation write.",
                "labels": [],
                "risk": "low",
            }
        payload["proposed_action"] = action
        payload["mode"] = mode

        inv.resolution = payload
        db.commit()
        emit(db, inv_id, type="resolution",
             title="Remediation plan drafted",
             agent="Resolution Agent",
             detail=payload["summary"],
             data={"immediate_mitigation": payload["immediate_mitigation"],
                   "permanent_fix": payload["permanent_fix"],
                   "proposed_action": action,
                   "rollback_plan": payload.get("rollback_plan")})
        return {"resolution": payload, "status": "resolving"}


# --------------------------------------------------------------------------- #
# Agent 7 — Claims + verification
# --------------------------------------------------------------------------- #
@agent_node("claims", "Hallucination & Verification Agent")
def claims_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        valid = sorted(_evidence_ids(state))
        prompt = claims_prompt(state.get("analysis", {}), state.get("resolution", {}), valid)
        result, _mode = _call_llm(
            rt, db, inv, system=BASE_RULES, prompt=prompt, schema=ClaimSet,
            fallback_fn=lambda: fallback.claims(state.get("analysis", {}), state.get("resolution", {})),
            temperature=0.1,
        )
        claims = []
        for c in result.claims:
            ids = [e for e in c.evidence_ids if e in set(valid)]
            claims.append({"id": c.id, "text": c.text, "claim_type": c.claim_type, "evidence_ids": ids})
        inv.claims = claims
        db.commit()
        emit(db, inv_id, type="claims_extracted", title=f"{len(claims)} factual claims extracted",
             agent="Hallucination & Verification Agent",
             data={"total": len(claims)})
        return {"claims": claims}


@agent_node("verify", "Hallucination & Verification Agent")
def verify_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        set_status(db, inv, "verifying", title="Verifying claims against collected evidence")
        index = build_evidence_index(state.get("knowledge", []), state.get("tool_evidence", []))
        claims = list(state.get("claims") or [])

        verification = verify_claims(claims, index)
        rounds = int(state.get("verification_rounds") or 0)
        revision_notes: list[str] = []

        # One bounded revision pass: drop contradicted/unsupported factual claims.
        if verification["has_blocking_issue"] and rounds < 1:
            revised, notes = revise_claims(claims, verification)
            if notes:
                second = verify_claims(revised, index)
                verification["revision_notes"] = notes
                verification["initial_groundedness_rate"] = verification["groundedness_rate"]
                verification.update(second)
                verification["revision_notes"] = notes
                claims = revised
                rounds += 1
                revision_notes = notes

        verification["rounds"] = rounds
        inv.claims = claims
        inv.verification = verification
        inv.resolution_status = "verification_pending"
        db.commit()

        for note in revision_notes:
            emit(db, inv_id, type="revision", title="Unsupported claim removed", detail=note,
                 level="warning", agent="Hallucination & Verification Agent")
        emit(db, inv_id, type="verification",
             title=(
                 f"Groundedness {verification['groundedness_rate']:.0%} · "
                 f"{verification['supported']}/{verification['total']} claims supported"
                 if verification.get("groundedness_rate") is not None
                 else "No verifiable claims produced"
             ),
             agent="Hallucination & Verification Agent",
             detail=f"{verification['contradicted']} contradicted, {verification['unsupported']} unsupported, "
                    f"{verification['insufficient']} insufficient evidence",
             data={"verification": verification},
             level="info" if not verification["has_blocking_issue"] else "warning")
        return {"claims": claims, "verification": verification, "verification_rounds": rounds}


# --------------------------------------------------------------------------- #
# Approval
# --------------------------------------------------------------------------- #
def _approval_payload(db, approval: Approval) -> dict:
    inv = db.get(Investigation, approval.investigation_id)
    return {
        "approval_id": approval.id,
        "investigation_id": approval.investigation_id,
        "incident_key": inv.incident_key if inv else None,
        "action_key": approval.action_key,
        "action_type": approval.action_type,
        "tool_name": approval.tool_name,
        "target": approval.target,
        "reason": approval.reason,
        "risk": approval.risk,
        "expected_outcome": approval.expected_outcome,
        "side_effects": approval.side_effects,
        "rollback": approval.rollback,
        "evidence": approval.evidence,
        "params_hash": approval.params_hash,
        "params": redact(approval.params),
        "status": approval.status,
    }


@agent_node("propose_action", "Resolution Agent")
def propose_action_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        resolution = state.get("resolution", {})
        action = resolution.get("proposed_action")
        if not action:
            emit(db, inv_id, type="decision", title="No external action proposed",
                 detail="The remediation plan requires human execution; no automated write was requested.",
                 agent="Resolution Agent")
            return {"approval": {"required": False}, "status": "approved"}

        analysis = state.get("analysis", {})
        primary = next(
            (h for h in analysis.get("hypotheses", []) if h["id"] == analysis.get("primary_hypothesis_id")),
            (analysis.get("hypotheses") or [{}])[0],
        )
        evidence_refs = []
        for eid in primary.get("supporting_evidence_ids", [])[:6]:
            cite = _citation_for(state, eid)
            if cite:
                evidence_refs.append(cite)

        if action["action_type"] == "create_github_issue":
            tool_name = "github_create_issue"
            repo = settings.github_repo or "demo-adapter"
            params = {
                "repo": settings.github_repo or None,
                "title": action.get("title", "")[:180],
                "body": action.get("body", "")[:6000],
                "labels": action.get("labels", [])[:6],
            }
            idem = hashlib.sha256(
                f"{inv_id}:{action['action_type']}:{json.dumps(params, sort_keys=True)}".encode()
            ).hexdigest()[:24]
            params["idempotency_key"] = idem
            target = repo
            side_effects = "Creates a public issue in the configured GitHub repository and notifies watchers."
        else:
            tool_name = "check_service_health"
            params = {"url": action.get("target"), "method": "GET"}
            target = action.get("target", "")
            side_effects = "Read-only outbound HTTP probe. No state is changed."

        params_hash = _hash_params(params)
        action_key = params_hash[:20]
        approval = db.scalar(
            select(Approval).where(
                Approval.investigation_id == inv_id, Approval.action_key == action_key
            )
        )
        is_new_approval = approval is None
        if approval is None:
            approval = Approval(
                investigation_id=inv_id,
                action_key=action_key,
                action_type=action["action_type"],
                tool_name=tool_name,
                target=str(target)[:240],
                reason=(resolution.get("summary") or "")[:1500],
                evidence=evidence_refs,
                risk=action.get("risk", "medium"),
                expected_outcome=(resolution.get("expected_outcome") or "")[:900],
                side_effects=side_effects,
                rollback=(resolution.get("rollback_plan") or "")[:900],
                params=params,
                params_hash=params_hash,
                status="pending",
            )
            db.add(approval)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                approval = db.scalar(
                    select(Approval).where(
                        Approval.investigation_id == inv_id, Approval.action_key == action_key
                    )
                )
        persist_status(db, inv, "awaiting_approval")
        db.commit()
        # Notify the respective organisation's administrators and approvers so
        # the human gate is actionable, not just visible to whoever opens the
        # request. Separation of duties is still enforced at decision time.
        if is_new_approval:
            notify_org_roles(
                db,
                org_id=inv.org_id,
                roles={"admin", "approver"},
                title=f"Approval required · {inv.incident_key}",
                body=(
                    f"{inv.title} — an authorised administrator or approver in your "
                    "organisation must approve the proposed action before it executes."
                ),
                type="approval_required",
                link=f"/investigations/{inv_id}",
                approval_id=approval.id,
                request_id=inv.incident_key,
                request_title=inv.title,
            )
        payload = _approval_payload(db, approval)
        emit(db, inv_id, type="approval_requested",
             title=f"Human approval required · {action['action_type'].replace('_', ' ')} · {approval.risk.upper()} risk",
             detail=action.get("title"),
             agent="Human-in-the-Loop Gate", level="warning",
             data={"approval": payload, "approval_id": approval.id})
        emit(db, inv_id, type="status", title="Workflow paused — awaiting human decision",
             data={"status": "awaiting_approval"}, level="warning")
        return {"approval": payload, "status": "awaiting_approval"}


@agent_node("await_approval", "Human-in-the-Loop Gate")
def await_approval_node(state: AgentState) -> dict:
    """LangGraph interrupt: no side effects, safe to re-run on resume."""
    payload = state.get("approval") or {}
    decision = interrupt(
        {
            "type": "approval_required",
            "approval_id": payload.get("approval_id"),
            "investigation_id": state["investigation_id"],
            "action_type": payload.get("action_type"),
            "risk": payload.get("risk"),
            "params_hash": payload.get("params_hash"),
        }
    )
    if not isinstance(decision, dict):
        decision = {"decision": "reject", "note": "Malformed approval response"}
    return {"decision": decision, "status": str(decision.get("decision", "reject"))}


# --------------------------------------------------------------------------- #
# Agent 8 — Execution
# --------------------------------------------------------------------------- #
@agent_node("execute", "Execution Agent")
def execute_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        approval_id = (state.get("approval") or {}).get("approval_id")
        approval = db.get(Approval, approval_id) if approval_id else None
        if approval is None:
            raise RuntimeError("Approval record not found; execution refused")
        if approval.status != "approved":
            emit(db, inv_id, type="execution_blocked",
                 title="Execution refused: approval is not in an approved state",
                 detail=f"approval status={approval.status}", level="error",
                 agent="Execution Agent")
            return {"execution": {"status": "blocked", "reason": approval.status},
                    "status": "failed",
                    "errors": list(state.get("errors") or []) + [
                        {"stage": "execute", "message": "Approval not approved"}]}

        # Parameter integrity: an approval is invalid if the action changed.
        if _hash_params(approval.params) != approval.params_hash:
            emit(db, inv_id, type="execution_blocked",
                 title="Execution refused: action parameters changed after approval",
                 level="error", agent="Execution Agent")
            approval.status = "invalidated"
            db.commit()
            return {"execution": {"status": "blocked", "reason": "parameters_changed"},
                    "status": "failed",
                    "errors": list(state.get("errors") or []) + [
                        {"stage": "execute", "message": "Approval parameters changed"}]}

        # Approver authority (defence in depth — API also enforces this).
        approver = db.get(User, approval.decided_by) if approval.decided_by else None
        from ..security import can_approve

        if approver is None or not can_approve(approver.role, approval.risk):
            emit(db, inv_id, type="security", level="error",
                 title="Execution refused: approver lacks authority for this risk level",
                 agent="Execution Agent")
            approval.status = "invalidated"
            db.commit()
            return {"execution": {"status": "blocked", "reason": "insufficient_authority"},
                    "status": "failed",
                    "errors": list(state.get("errors") or []) + [
                        {"stage": "execute", "message": "Approver lacks authority"}]}

        idem_key = f"{inv_id}:{approval.action_key}"
        existing = db.scalar(select(ExecutionRecord).where(ExecutionRecord.idempotency_key == idem_key))
        if existing is not None:
            emit(db, inv_id, type="execution_deduplicated",
                 title="Duplicate execution prevented",
                 detail=f"Existing execution {existing.id} (status={existing.status}) reused.",
                 agent="Execution Agent", level="warning")
            return {
                "execution": {
                    "status": existing.status,
                    "execution_id": existing.id,
                    "tool_name": existing.tool_name,
                    "response": existing.response,
                    "verification": existing.verification,
                    "is_demo": existing.is_demo,
                    "deduplicated": True,
                },
                "status": "executing",
            }

        persist_status(db, inv, "executing")
        db.commit()
        emit(db, inv_id, type="execution_start",
             title=f"Executing approved action via {approval.tool_name}",
             detail=f"approval {approval.id} · params hash {approval.params_hash[:12]}…",
             agent="Execution Agent",
             data={"approval_id": approval.id, "tool": approval.tool_name,
                   "params": redact(approval.params)})

        record = ExecutionRecord(
            investigation_id=inv_id,
            approval_id=approval.id,
            tool_name=approval.tool_name,
            params=approval.params,
            idempotency_key=idem_key,
            status="running",
            executed_by=approval.decided_by,
        )
        db.add(record)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.scalar(select(ExecutionRecord).where(ExecutionRecord.idempotency_key == idem_key))
            return {
                "execution": {"status": (existing.status if existing else "unknown"),
                              "deduplicated": True},
                "status": "executing",
            }

        try:
            ctx = rt.tool_context(db)
            result = registry.execute(
                approval.tool_name,
                approval.params,
                ctx,
                phase="execution",
                max_attempts=1,  # never blindly retry a write
            )

            verified = False
            verification_detail = ""
            if result.ok:
                out = result.output
                if approval.tool_name == "github_create_issue":
                    verified = bool(out.get("verified")) and not out.get("is_demo")
                    verification_detail = out.get("message", "")
                    final_status = "succeeded" if verified else ("demo_only" if out.get("is_demo") else "unknown")
                else:
                    verified = bool(out.get("ok"))
                    verification_detail = f"Probe status={out.get('status_code')} ok={out.get('ok')}"
                    final_status = "succeeded" if verified else "failed"
            else:
                final_status = "failed"
                verification_detail = result.error or "Tool execution failed"

            record.status = final_status
            record.response = redact(result.output)
            record.is_demo = result.is_demo
            record.latency_ms = result.latency_ms
            record.error = result.error
            record.verification = {
                "verified": verified,
                "method": (
                    "read-back of the created issue" if approval.tool_name == "github_create_issue"
                    else "independent interpretation of the probe result"
                ),
                "detail": verification_detail,
                "verified_at": datetime.now(timezone.utc).isoformat(),
            }
            # The approval decision is immutable: it stays "approved" so audit and
            # history always show the human decision. The execution outcome lives
            # on the ExecutionRecord and never overwrites the decision.
            inv.resolution_status = (
                "mitigated_pending_business_verification" if verified else "unresolved"
            )
            db.commit()

            emit(db, inv_id,
                 type="execution_result",
                 title=(
                     f"Execution {final_status}"
                     + (" · outcome verified" if verified else " · not verified")
                 ),
                 agent="Execution Agent",
                 level="info" if verified else "error",
                 detail=verification_detail,
                 data={"execution_id": record.id, "status": final_status,
                       "verified": verified, "is_demo": result.is_demo,
                       "latency_ms": result.latency_ms})

            return {
                "execution": {
                    "status": final_status,
                    "execution_id": record.id,
                    "tool_name": approval.tool_name,
                    "response": redact(result.output),
                    "verification": record.verification,
                    "is_demo": result.is_demo,
                    "deduplicated": False,
                },
                "status": "executing",
            }
        except Exception as exc:  # noqa: BLE001
            # A failure after the action started must never leave the record in
            # "running"; the anomaly has to be visible to responders.
            logger.exception("execution failed for %s", inv_id)
            db.rollback()
            verification = {
                "verified": False,
                "method": "execution",
                "detail": f"Execution failed before verification: {str(exc)[:400]}",
                "verified_at": datetime.now(timezone.utc).isoformat(),
            }
            record = db.get(ExecutionRecord, record.id)
            if record is not None:
                record.status = "failed"
                record.error = str(exc)[:600]
                record.verification = verification
                db.commit()
            emit(db, inv_id, type="execution_result", title="Execution failed",
                 detail=str(exc)[:600], agent="Execution Agent", level="error",
                 data={"execution_id": record.id if record else None,
                       "status": "failed", "verified": False})
            return {
                "execution": {
                    "status": "failed",
                    "execution_id": record.id if record else None,
                    "tool_name": approval.tool_name,
                    "response": {},
                    "verification": verification,
                    "is_demo": False,
                    "error": str(exc)[:600],
                },
                "status": "failed",
                "errors": state.get("errors", []) + [
                    {"stage": "execute", "message": str(exc)[:300]}
                ],
            }


# --------------------------------------------------------------------------- #
# Agent 9 — Report
# --------------------------------------------------------------------------- #
@agent_node("report", "Reporting Agent")
def report_node(state: AgentState) -> dict:
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        set_status(db, inv, "reporting", title="Assembling the structured incident report")

        interpretation = state.get("interpretation", {})
        analysis = state.get("analysis", {})
        resolution = state.get("resolution", {})
        verification = state.get("verification", {})
        execution = state.get("execution")
        decision = state.get("decision") or {}
        if decision.get("decision") == "reject":
            execution = {"status": "not_executed", "reason": "Rejected by approver",
                         "note": decision.get("note")}
        else:
            # The persisted record is authoritative. Graph state can be stale if
            # a previous run on the same thread failed before reporting back.
            record_row = db.scalar(
                select(ExecutionRecord)
                .where(ExecutionRecord.investigation_id == inv_id)
                .order_by(ExecutionRecord.created_at.desc())
            )
            if record_row is not None:
                execution = {
                    "status": record_row.status,
                    "execution_id": record_row.id,
                    "tool_name": record_row.tool_name,
                    "response": record_row.response,
                    "verification": record_row.verification or {},
                    "is_demo": record_row.is_demo,
                    "latency_ms": record_row.latency_ms,
                    "error": record_row.error,
                }

        narrative, mode = _call_llm(
            rt, db, inv, system=BASE_RULES,
            prompt=report_prompt(interpretation, analysis, resolution, verification, execution,
                                 [_citation_for(state, e) for e in _evidence_ids(state)][:8]),
            schema=ReportNarrative,
            fallback_fn=lambda: fallback.report(interpretation, analysis, resolution, verification, execution),
            temperature=0.2,
        )

        # ----- deterministic metrics (never invented) -----
        tool_rows = db.scalars(
            select(ToolInvocation).where(ToolInvocation.investigation_id == inv_id)
        ).all()
        agent_tools = [t for t in tool_rows if t.phase in {"diagnostic", "knowledge"}]
        tool_success = (
            sum(1 for t in agent_tools if t.status == "success") / len(agent_tools)
            if agent_tools else None
        )
        plan_tasks = (state.get("plan") or {}).get("tasks", [])
        task_completion = None
        if plan_tasks:
            executed_stages = {k for k in (state.get("agent_latencies") or {})}
            stage_map = {"knowledge": "knowledge", "diagnostic": "diagnose", "rca": "analyze",
                         "resolution": "resolve", "verification": "verify"}
            done = sum(1 for t in plan_tasks if stage_map.get(t.get("agent")) in executed_stages)
            task_completion = round(done / len(plan_tasks), 4)

        latencies = state.get("agent_latencies") or {}
        created = _as_utc(inv.created_at)
        total_latency = int((datetime.now(timezone.utc) - created).total_seconds() * 1000) if created else None

        approval_row = None
        if (state.get("approval") or {}).get("approval_id"):
            approval_row = db.get(Approval, state["approval"]["approval_id"])

        exec_verified = bool((execution or {}).get("verification", {}).get("verified"))
        exec_status = (execution or {}).get("status")

        if inv.status == "cancelled":
            resolution_status = "cancelled"
            final_status = "cancelled"
        elif decision.get("decision") == "reject":
            resolution_status = "unresolved"
            final_status = "rejected"
        elif exec_status in {"succeeded", "demo_only"} and exec_verified:
            resolution_status = "resolved_verified"
            final_status = "completed"
        elif exec_status == "demo_only":
            # The demo adapter did not perform a real external write; never claim resolution.
            resolution_status = "demo_execution_unverified"
            final_status = "partially_completed"
        elif exec_status == "succeeded" and not exec_verified:
            resolution_status = "action_executed_unverified"
            final_status = "partially_completed"
        elif exec_status in {"failed", "unknown"}:
            resolution_status = "unresolved"
            final_status = "partially_completed"
        elif analysis.get("evidence_sufficient"):
            resolution_status = "awaiting_action"
            final_status = "partially_completed"
        else:
            resolution_status = "unresolved"
            final_status = "partially_completed"

        citations = []
        for eid in _evidence_ids(state):
            cite = _citation_for(state, eid)
            if cite:
                citations.append(cite)

        report = {
            "incident_id": inv.incident_key,
            "investigation_id": inv.id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "original_request": inv.request,
            "business_context": inv.business_context,
            "executive_summary": narrative.executive_summary,
            "business_objective": inv.business_objective,
            "business_impact": inv.business_impact,
            "severity": inv.severity,
            "incident_type": inv.incident_type,
            "affected_services": inv.affected_services,
            "technical_summary": narrative.technical_summary,
            "root_cause_statement": narrative.root_cause_statement,
            "root_cause_confirmed": bool(
                analysis.get("evidence_sufficient") and exec_verified
            ),
            "hypotheses": analysis.get("hypotheses", []),
            "primary_hypothesis_id": analysis.get("primary_hypothesis_id"),
            "contradictions": analysis.get("contradictions", []),
            "investigation_plan": plan_tasks,
            "retrieved_knowledge": [
                {k: v for k, v in item.items() if k != "text"} | {"excerpt": item["text"][:400]}
                for item in state.get("knowledge", [])
            ],
            "tool_evidence": [
                {
                    "evidence_id": t["evidence_id"], "tool": t["tool_name"], "status": t["status"],
                    "is_demo": t.get("is_demo"), "latency_ms": t.get("latency_ms"),
                    "error": t.get("error"),
                }
                for t in state.get("tool_evidence", [])
            ],
            "recommended_remediation": {
                "summary": resolution.get("summary"),
                "immediate_mitigation": resolution.get("immediate_mitigation", []),
                "permanent_fix": resolution.get("permanent_fix", []),
                "risk_notes": resolution.get("risk_notes", []),
                "rollback_plan": resolution.get("rollback_plan"),
                "expected_outcome": resolution.get("expected_outcome"),
            },
            "claims": state.get("claims", []),
            "verification": {
                "groundedness_rate": verification.get("groundedness_rate"),
                "citation_validity_rate": verification.get("citation_validity_rate"),
                "supported": verification.get("supported"),
                "unsupported": verification.get("unsupported"),
                "contradicted": verification.get("contradicted"),
                "insufficient": verification.get("insufficient"),
                "method": verification.get("method"),
                "claims": verification.get("claims", []),
                "revision_notes": verification.get("revision_notes", []),
            },
            "approval": (
                {
                    "approval_id": approval_row.id,
                    "status": approval_row.status,
                    "risk": approval_row.risk,
                    "decided_by": approval_row.decided_by_name,
                    "decided_at": approval_row.decided_at.isoformat() if approval_row.decided_at else None,
                    "decision_note": approval_row.decision_note,
                    "action_type": approval_row.action_type,
                    "target": approval_row.target,
                }
                if approval_row else {"status": "not_required"}
            ),
            "executed_actions": (
                [{
                    "execution_id": (execution or {}).get("execution_id"),
                    "tool": (execution or {}).get("tool_name"),
                    "status": exec_status,
                    "is_demo": (execution or {}).get("is_demo"),
                    "response": (execution or {}).get("response"),
                    "error": (execution or {}).get("error"),
                }] if execution else []
            ),
            "execution_verification": (execution or {}).get("verification", {"verified": False, "detail": "No action executed"}),
            "resolution_status": resolution_status,
            "resolution_status_statement": narrative.resolution_status_statement,
            "remaining_risks": narrative.remaining_risks,
            "recommended_next_steps": narrative.recommended_next_steps,
            "confidence_statement": narrative.confidence_statement,
            "citations": citations,
            "mode": mode,
            "metrics": {
                "groundedness_rate": verification.get("groundedness_rate"),
                "citation_validity_rate": verification.get("citation_validity_rate"),
                "tool_success_rate": round(tool_success, 4) if tool_success is not None else None,
                "task_completion_rate": task_completion,
                "agent_latency_ms": latencies,
                "total_latency_ms": total_latency,
                "llm_calls": inv.llm_calls,
                "tokens_used": inv.tokens_used,
            },
        }

        inv.report = report
        inv.evaluation = report["metrics"]
        inv.resolution_status = resolution_status
        persist_status(db, inv, final_status)
        inv.latency_ms = total_latency
        inv.completed_at = datetime.now(timezone.utc)
        db.commit()

        emit(db, inv_id, type="report_ready",
             title=f"Incident report ready · resolution status: {resolution_status.replace('_', ' ')}",
             agent="Reporting Agent",
             data={"resolution_status": resolution_status,
                   "groundedness_rate": verification.get("groundedness_rate")},
             level="info" if resolution_status in {"resolved_verified", "awaiting_action"} else "warning")
        emit(db, inv_id, type="workflow_completed", title=f"Workflow finished: {final_status}",
             data={"status": final_status})
        return {"report": report, "status": final_status}


@agent_node("rejected", "Human-in-the-Loop Gate")
def rejected_node(state: AgentState) -> dict:
    """Record the rejection; no execution path exists from here."""
    inv_id = state["investigation_id"]
    rt = Runtime(inv_id, state.get("fault_injection"))
    with rt.db() as db:
        inv = _get_inv(db, inv_id)
        decision = state.get("decision") or {}
        # Do not mark the investigation terminal here: the report node runs next
        # and commits both the report and the terminal status in one transaction.
        # Marking it terminal early let a status poller fetch a report that did not
        # exist yet, returning a spurious 409.
        inv.resolution_status = "unresolved"
        db.commit()
        emit(db, inv_id, type="rejected",
             title="Action rejected by approver — nothing was executed",
             detail=decision.get("note"), agent="Human-in-the-Loop Gate", level="warning")
        return {"execution": {"status": "not_executed", "reason": "rejected"}, "status": "rejected"}
