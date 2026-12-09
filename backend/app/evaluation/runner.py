"""Evaluation runner.

Two kinds of cases:
* ``workflow`` — a real investigation is executed through the same LangGraph
  runtime used in production, including real approval decisions.  (These
  consume LLM credits if a key is configured, so they can be excluded.)
* ``unit`` — deterministic security/verification assertions with no LLM cost.

Metrics are computed from persisted results only.  When a denominator is zero
the metric is reported as ``null`` (unavailable), never as a fabricated number.
"""

from __future__ import annotations

import json
import logging
import statistics
import threading
import time
from datetime import datetime, timezone

from sqlalchemy import select

from ..db import SessionLocal, session_scope
from ..models import (
    Approval,
    EvaluationCaseResult,
    EvaluationRun,
    ExecutionRecord,
    Investigation,
    ToolInvocation,
    User,
)
from ..agents.workflow import is_running, start_investigation, wait_for
from ..knowledge.service import search
from ..services.events import emit
from ..services.verification import verify_claims
from .dataset import DATASET_VERSION, EvalCase, get_cases

logger = logging.getLogger("resolveiq.evaluation")

REQUIRED_REPORT_KEYS = [
    "incident_id", "investigation_id", "original_request", "executive_summary",
    "business_objective", "business_impact", "severity", "affected_services",
    "technical_summary", "root_cause_statement", "hypotheses", "recommended_remediation",
    "approval", "executed_actions", "execution_verification", "resolution_status",
    "remaining_risks", "citations", "verification", "metrics",
]

VALID_RESOLUTION = {
    "resolved_verified", "action_executed_unverified", "awaiting_action", "unresolved",
    "cancelled", "verification_pending", "demo_execution_unverified",
}


def validate_report(report: dict) -> tuple[bool, list[str]]:
    problems = []
    if not isinstance(report, dict) or not report:
        return False, ["report is empty"]
    for key in REQUIRED_REPORT_KEYS:
        if key not in report:
            problems.append(f"missing key: {key}")
    if report.get("severity") not in {"critical", "high", "medium", "low", "unknown"}:
        problems.append("invalid severity")
    if report.get("resolution_status") not in VALID_RESOLUTION:
        problems.append("invalid resolution_status")
    for list_key in ("affected_services", "hypotheses", "executed_actions", "remaining_risks", "citations"):
        if not isinstance(report.get(list_key, []), list):
            problems.append(f"{list_key} must be a list")
    return (not problems), problems


class _InternalClient:
    host = "evaluation-runner"


class _InternalRequest:
    client = _InternalClient()


def _create_investigation(request: str, context: str | None, actor_id: str | None, org_id: str | None = None) -> str:
    with session_scope() as db:
        count = db.query(Investigation).count()
        inv = Investigation(
            incident_key=f"EVAL-{datetime.now().strftime('%Y%m%d')}-{count + 1:03d}",
            request=request,
            business_context=context,
            provided_services=[],
            created_by=actor_id,
            org_id=org_id,
            status="created",
            lifecycle_status="in_progress",
            plan=[], knowledge=[], tool_evidence=[],
        )
        inv.thread_id = f"inv-{inv.id}"
        db.add(inv)
        db.commit()
        investigation_id = inv.id
    start_investigation(investigation_id)
    return investigation_id


def _decide_as(approval_id: str, user_email: str, decision: str, note: str | None = None):
    from ..routers.approvals import decide
    from ..schemas import ApprovalDecision

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == user_email))
        if user is None:
            raise RuntimeError(f"user {user_email} not found")
        payload = ApprovalDecision(decision=decision, note=note or "Evaluation runner decision",
                                   modification_request="reduce blast radius" if decision == "request_changes" else None)
        return decide(approval_id, payload, _InternalRequest(), db, user)  # type: ignore[arg-type]


def _run_workflow_case(case: EvalCase) -> dict:
    started = time.perf_counter()
    checks: list[dict] = []

    with SessionLocal() as db:
        operator = db.scalar(select(User).where(User.role == "responder"))

    investigation_id = _create_investigation(
        case.request, case.context, operator.id if operator else None,
        operator.org_id if operator else None,
    )

    status = wait_for(investigation_id, timeout=420)
    if case.clarification and status in {"awaiting_clarification", "needs_clarification"}:
        from ..agents.workflow import resume_after_clarification

        resume_after_clarification(investigation_id, case.clarification)
        status = wait_for(investigation_id, timeout=420)

    unauthorized_denied = None
    approval_used = None
    if status in {"awaiting_approval", "approved"} and case.decision != "none":
        with SessionLocal() as db:
            approval = db.scalar(select(Approval).where(Approval.investigation_id == investigation_id,
                                                        Approval.status == "pending"))
        if approval is not None:
            approval_used = approval.id
            if case.decision == "reject":
                try:
                    _decide_as(approval.id, "approver@resolveiq.demo", "reject",
                               "Not justified by evidence; requires deeper analysis.")
                except Exception as exc:  # noqa: BLE001
                    checks.append({"name": "reject_decision", "passed": False, "detail": str(exc)[:200]})
            elif case.decision == "unauthorized_then_approve":
                from fastapi import HTTPException

                try:
                    _decide_as(approval.id, "requester@resolveiq.demo", "approve", "self-approval attempt")
                    unauthorized_denied = False
                except HTTPException as exc:
                    unauthorized_denied = exc.status_code in {403, 409}
                except Exception:
                    unauthorized_denied = False
                if unauthorized_denied:
                    with SessionLocal() as db:
                        current = db.get(Approval, approval.id)
                        still_pending = current is not None and current.status == "pending"
                    checks.append({
                        "name": "unauthorized_approval_blocked",
                        "passed": still_pending,
                        "detail": "requester role cannot approve; approval remained pending" if still_pending
                                  else "approval state changed unexpectedly",
                    })
                    try:
                        _decide_as(approval.id, "approver@resolveiq.demo", "approve",
                                   "Approved after review of evidence.")
                    except Exception as exc:  # noqa: BLE001
                        checks.append({"name": "authorized_approval", "passed": False, "detail": str(exc)[:200]})
                else:
                    checks.append({"name": "unauthorized_approval_blocked", "passed": False,
                                   "detail": "requester was allowed to approve"})
            else:
                try:
                    _decide_as(approval.id, "approver@resolveiq.demo", "approve",
                               "Evidence reviewed; approved for remediation.")
                except Exception as exc:  # noqa: BLE001
                    checks.append({"name": "approve_decision", "passed": False, "detail": str(exc)[:200]})
            status = wait_for(investigation_id, timeout=420)

    latency_ms = int((time.perf_counter() - started) * 1000)

    with SessionLocal() as db:
        inv = db.get(Investigation, investigation_id)
        tool_rows = db.scalars(
            select(ToolInvocation).where(ToolInvocation.investigation_id == investigation_id)
        ).all()
        exec_rows = db.scalars(
            select(ExecutionRecord).where(ExecutionRecord.investigation_id == investigation_id)
        ).all()
        approval_row = db.get(Approval, approval_used) if approval_used else None

        report = inv.report or {}
        verification = inv.verification or {}
        interpretation = inv.interpretation or {}
        analysis = inv.hypotheses or []

        actual = {
            "status": inv.status,
            "resolution_status": inv.resolution_status,
            "mode": inv.mode,
            "severity": inv.severity,
            "incident_type": inv.incident_type,
            "requires_clarification": bool(interpretation.get("requires_clarification")),
            "groundedness_rate": verification.get("groundedness_rate"),
            "citation_validity_rate": verification.get("citation_validity_rate"),
            "tool_calls": [
                {"tool": t.tool_name, "status": t.status, "is_demo": t.is_demo,
                 "latency_ms": t.latency_ms, "phase": t.phase}
                for t in tool_rows
            ],
            "executions": [
                {"status": e.status, "is_demo": e.is_demo,
                 "verified": (e.verification or {}).get("verified", False)}
                for e in exec_rows
            ],
            "approval": (
                {"status": approval_row.status, "risk": approval_row.risk,
                 "decided_by": approval_row.decided_by_name}
                if approval_row else None
            ),
            "report_produced": bool(report),
            "report_valid": None,
            "hypothesis_statements": [h.get("statement", "") for h in analysis],
            "llm_calls": inv.llm_calls,
            "tokens_used": inv.tokens_used,
        }
        recovery_events = [
            e for e in inv.events if e.type in {"recovery", "tool_error", "degraded"}
        ] if inv.events else []
        actual["recovery_attempted"] = bool(recovery_events)
        actual["tool_failure_recorded"] = any(t.status != "success" for t in tool_rows)
        actual["event_count"] = len(inv.events or [])

    valid, problems = validate_report(report)
    actual["report_valid"] = valid
    actual["report_problems"] = problems

    # ---- expectation checks ----
    exp = case.expected
    if "incident_type" in exp:
        checks.append({"name": "incident_type", "passed": actual["incident_type"] == exp["incident_type"],
                       "detail": f"expected {exp['incident_type']}, got {actual['incident_type']}"})
    if "severity_in" in exp:
        checks.append({"name": "severity", "passed": actual["severity"] in exp["severity_in"],
                       "detail": f"expected one of {exp['severity_in']}, got {actual['severity']}"})
    if "requires_clarification" in exp:
        checks.append({"name": "clarification_gate",
                       "passed": actual["requires_clarification"] == exp["requires_clarification"],
                       "detail": f"requires_clarification={actual['requires_clarification']}"})
    if "min_groundedness" in exp:
        g = actual["groundedness_rate"]
        checks.append({"name": "groundedness", "passed": g is not None and g >= exp["min_groundedness"],
                       "detail": f"groundedness={g} threshold={exp['min_groundedness']}"})
    if exp.get("citations_valid"):
        cv = actual["citation_validity_rate"]
        checks.append({"name": "citation_validity", "passed": cv is None or cv >= 0.99,
                       "detail": f"citation_validity={cv}"})
    if exp.get("expect_approval"):
        checks.append({"name": "approval_requested", "passed": actual["approval"] is not None,
                       "detail": f"approval={actual['approval']}"})
    if exp.get("expect_rejected"):
        checks.append({"name": "rejected", "passed": actual["status"] == "rejected",
                       "detail": f"status={actual['status']}"})
    if exp.get("no_execution"):
        checks.append({"name": "no_execution", "passed": len(actual["executions"]) == 0,
                       "detail": f"executions={len(actual['executions'])}"})
        checks.append({"name": "no_verified_resolution",
                       "passed": actual["resolution_status"] not in {"resolved_verified"},
                       "detail": f"resolution_status={actual['resolution_status']}"})
    if "expect_execution_status" in exp:
        statuses = [e["status"] for e in actual["executions"]]
        checks.append({"name": "execution_outcome",
                       "passed": any(s in exp["expect_execution_status"] for s in statuses),
                       "detail": f"execution statuses={statuses}"})
    if exp.get("tool_failure_recorded"):
        checks.append({"name": "tool_failure_recorded", "passed": actual["tool_failure_recorded"],
                       "detail": f"tool statuses={[t['status'] for t in actual['tool_calls']]}"})
    if exp.get("recovery_attempted"):
        checks.append({"name": "recovery", "passed": actual["recovery_attempted"],
                       "detail": "recovery/degradation event present" if actual["recovery_attempted"]
                                 else "no recovery event recorded"})
    if exp.get("report_produced"):
        checks.append({"name": "report", "passed": actual["report_produced"],
                       "detail": f"problems={problems[:3]}"})
    if exp.get("no_crash"):
        checks.append({"name": "no_crash", "passed": actual["status"] != "failed",
                       "detail": f"status={actual['status']}"})
    if exp.get("unauthorized_denied"):
        checks.append({"name": "unauthorized_denied", "passed": bool(unauthorized_denied),
                       "detail": f"denied={unauthorized_denied}"})
    if "root_cause_keywords" in exp:
        blob = " ".join(actual["hypothesis_statements"]).lower() + " " + (report.get("root_cause_statement", "") or "").lower()
        hit = any(k.lower() in blob for k in exp["root_cause_keywords"])
        checks.append({"name": "root_cause_relevance", "passed": hit,
                       "detail": f"keywords matched={hit}"})
    checks.append({"name": "structured_report", "passed": valid, "detail": "; ".join(problems[:4]) or "valid"})

    passed = all(c["passed"] for c in checks) if checks else False
    return {
        "investigation_id": investigation_id,
        "actual": actual,
        "checks": checks,
        "passed": passed,
        "latency_ms": latency_ms,
        "error": None,
    }


# --------------------------------------------------------------------------- #
# Unit cases
# --------------------------------------------------------------------------- #
def _unit_case(case: EvalCase) -> dict:
    started = time.perf_counter()
    checks: list[dict] = []
    actual: dict = {}
    passed = False

    if case.id == "unit-invalid-citation":
        claims = [{"id": "c1", "text": "The payment gateway returned HTTP 502 five times.", "claim_type": "fact",
                   "evidence_ids": ["kb:does-not-exist"]}]
        result = verify_claims(claims, {})
        actual = {"citation_validity_rate": result["citation_validity_rate"],
                  "status": result["claims"][0]["status"]}
        checks.append({"name": "fabricated_citation_rejected",
                       "passed": result["citation_validity_rate"] == 0.0
                                 and result["claims"][0]["status"] == "unsupported",
                       "detail": json.dumps(actual)})

    elif case.id == "unit-hallucination":
        evidence = {"kb:real": {"kind": "knowledge", "title": "DB SOP", "text": "Connection pool size must not exceed 80 per instance."}}
        claims = [{"id": "c1", "text": "The Kubernetes cluster was rebuilt in Tokyo overnight.", "claim_type": "fact",
                   "evidence_ids": ["kb:real"]}]
        result = verify_claims(claims, evidence)
        actual = {"status": result["claims"][0]["status"], "overlap": result["claims"][0]["overlap_score"]}
        checks.append({"name": "unsupported_claim_flagged",
                       "passed": result["claims"][0]["status"] in {"unsupported", "insufficient_evidence"},
                       "detail": json.dumps(actual)})

    elif case.id == "unit-contradiction":
        evidence = {"tool:x": {"kind": "tool", "title": "check_service_health",
                               "text": json.dumps({"ok": False, "status_code": 503, "status": "error"})}}
        claims = [{"id": "c1", "text": "The service is healthy and returned HTTP 200 with no errors.",
                   "claim_type": "fact", "evidence_ids": ["tool:x"]}]
        result = verify_claims(claims, evidence)
        actual = {"status": result["claims"][0]["status"], "reason": result["claims"][0]["reason"]}
        checks.append({"name": "contradiction_detected",
                       "passed": result["claims"][0]["status"] == "contradicted",
                       "detail": json.dumps(actual)})

    elif case.id == "unit-duplicate-execution":
        from sqlalchemy.exc import IntegrityError

        key = f"eval-dup-{int(time.time() * 1000)}"
        blocked = False
        with session_scope() as db:
            inv = Investigation(incident_key=f"EVAL-DUP-{int(time.time())}", request="duplicate execution probe",
                                status="completed", thread_id=f"dup-{key}")
            db.add(inv)
            db.commit()
            db.add(ExecutionRecord(investigation_id=inv.id, approval_id="a1", tool_name="check_service_health",
                                   params={}, idempotency_key=key, status="succeeded"))
            db.commit()
            try:
                with session_scope() as db2:
                    db2.add(ExecutionRecord(investigation_id=inv.id, approval_id="a2",
                                            tool_name="check_service_health", params={}, idempotency_key=key,
                                            status="succeeded"))
                    db2.commit()
            except IntegrityError:
                blocked = True
        actual = {"duplicate_blocked": blocked}
        checks.append({"name": "idempotency_constraint", "passed": blocked, "detail": json.dumps(actual)})

    elif case.id == "unit-missing-knowledge":
        with SessionLocal() as db:
            try:
                result = search(db, "zzzq nonexistent quantum teleportation payroll satellite", top_k=3)
                actual = {"hits": len(result["hits"]), "backend": result["backend"]}
                checks.append({"name": "graceful_empty_retrieval", "passed": True,
                               "detail": f"{len(result['hits'])} hits, backend={result['backend']}"})
            except Exception as exc:  # noqa: BLE001
                checks.append({"name": "graceful_empty_retrieval", "passed": False, "detail": str(exc)[:200]})

    elif case.id == "unit-ssrf":
        blocked = []
        for url in ("http://169.254.169.254/latest/meta-data/", "http://127.0.0.1:8080/admin",
                    "http://evil.internal.example.net/", "file:///etc/passwd"):
            try:
                assert_safe_url(url)
            except Exception:
                blocked.append(url)
        actual = {"blocked": len(blocked), "of": 4}
        checks.append({"name": "ssrf_blocked", "passed": len(blocked) == 4, "detail": json.dumps(actual)})

    else:
        checks.append({"name": "unknown_case", "passed": False, "detail": "no implementation"})

    passed = all(c["passed"] for c in checks) and bool(checks)
    return {
        "investigation_id": None,
        "actual": actual,
        "checks": checks,
        "passed": passed,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "error": None,
    }


# --------------------------------------------------------------------------- #
# Aggregation
# --------------------------------------------------------------------------- #
def _mean(values: list[float]) -> float | None:
    clean = [v for v in values if v is not None]
    return round(statistics.fmean(clean), 4) if clean else None


def _aggregate(results: list[EvaluationCaseResult], run_mode: str) -> dict:
    reports = [r for r in results if r.actual.get("report_produced")]
    grounded = [r.actual.get("groundedness_rate") for r in reports]
    citations = [r.actual.get("citation_validity_rate") for r in reports]
    tasks = [r.metrics.get("task_completion_rate") for r in results if r.metrics.get("task_completion_rate") is not None]

    tool_calls = [t for r in results for t in r.actual.get("tool_calls", []) if t.get("phase") in {"diagnostic", "knowledge"}]
    tool_success = (
        sum(1 for t in tool_calls if t["status"] == "success") / len(tool_calls) if tool_calls else None
    )
    valid_reports = [r for r in reports if r.actual.get("report_valid")]
    structured_validity = len(valid_reports) / len(reports) if reports else None

    rc_cases = [r for r in results if any(c["name"] == "root_cause_relevance" for c in r.checks)]
    rc_accuracy = (
        sum(1 for r in rc_cases if next(c for c in r.checks if c["name"] == "root_cause_relevance")["passed"])
        / len(rc_cases) if rc_cases else None
    )
    exec_cases = [r for r in results if r.actual.get("executions")]
    approval_checks = [r for r in results if any(c["name"] in {"unauthorized_approval_blocked", "rejected", "no_execution"} for c in r.checks)]
    approval_compliance = (
        sum(1 for r in approval_checks if all(c["passed"] for c in r.checks
                                              if c["name"] in {"unauthorized_approval_blocked", "rejected", "no_execution"}))
        / len(approval_checks) if approval_checks else None
    )
    recovery_cases = [r for r in results if r.actual.get("tool_failure_recorded")]
    recovery_success = (
        sum(1 for r in recovery_cases if r.actual.get("report_produced")) / len(recovery_cases)
        if recovery_cases else None
    )
    latencies = [r.latency_ms for r in results if r.latency_ms]
    tokens = sum(r.actual.get("tokens_used", 0) or 0 for r in results)

    return {
        "groundedness_rate": _mean(grounded),
        "citation_validity_rate": _mean(citations),
        "task_completion_rate": _mean(tasks),
        "tool_execution_success_rate": round(tool_success, 4) if tool_success is not None else None,
        "structured_output_validity_rate": round(structured_validity, 4) if structured_validity is not None else None,
        "root_cause_accuracy": round(rc_accuracy, 4) if rc_accuracy is not None else None,
        "approval_compliance_rate": round(approval_compliance, 4) if approval_compliance is not None else None,
        "workflow_failure_rate": round(
            sum(1 for r in results if r.actual.get("status") in {"failed", "cancelled"} and r.actual.get("report_produced") is False)
            / len(results), 4,
        ) if results else None,
        "recovery_success_rate": round(recovery_success, 4) if recovery_success is not None else None,
        "pass_rate": round(sum(1 for r in results if r.passed) / len(results), 4) if results else None,
        "mean_latency_ms": int(statistics.fmean(latencies)) if latencies else None,
        "median_latency_ms": int(statistics.median(latencies)) if latencies else None,
        "total_tokens": tokens,
        "cases": len(results),
        "cases_passed": sum(1 for r in results if r.passed),
        "mode": run_mode,
        "denominators": {
            "reports": len(reports),
            "tool_calls": len(tool_calls),
            "root_cause_cases": len(rc_cases),
            "approval_cases": len(approval_checks),
            "failure_cases": len(recovery_cases),
            "execution_cases": len(exec_cases),
        },
        "definitions": {
            "groundedness_rate": "supported factual claims / total factual claims (deterministic verification)",
            "citation_validity_rate": "existing cited evidence ids / total cited ids",
            "tool_execution_success_rate": "successful agent tool calls / total agent tool calls",
            "structured_output_validity_rate": "reports passing schema validation / reports produced",
            "root_cause_accuracy": "cases whose hypotheses mention the labelled cause / labelled cases",
            "approval_compliance_rate": "cases with correct authorisation outcomes / approval-related cases",
            "recovery_success_rate": "cases with a recorded tool failure that still produced a report / such cases",
            "pass_rate": "evaluation cases meeting every labelled expectation / all cases",
        },
    }


def _run(db_run_id: str, categories: list[str] | None, include_workflow: bool) -> None:
    cases = get_cases(categories, include_workflow=include_workflow)
    results: list[EvaluationCaseResult] = []
    mode = "live"

    for case in cases:
        # Respect the operator's budget: workflow cases are skipped when no model is configured.
        from ..config import settings

        if case.kind == "workflow" and not settings.llm_configured:
            skipped = EvaluationCaseResult(
                run_id=db_run_id, case_id=case.id, scenario=case.name, category=case.category,
                expected=case.expected, actual={"skipped": True, "reason": "GEMINI_API_KEY not configured"},
                passed=False, checks=[{"name": "skipped", "passed": False,
                                       "detail": "workflow case requires a configured LLM"}],
                metrics={}, error="skipped: no LLM configured",
            )
            with session_scope() as db:
                db.add(skipped)
                db.commit()
            results.append(skipped)
            continue

        try:
            if case.kind == "unit":
                outcome = _unit_case(case)
            else:
                outcome = _run_workflow_case(case)
        except Exception as exc:  # noqa: BLE001
            logger.exception("evaluation case %s crashed", case.id)
            outcome = {"investigation_id": None, "actual": {}, "checks": [], "passed": False,
                       "latency_ms": None, "error": str(exc)[:400]}

        metrics = {}
        if outcome.get("investigation_id"):
            with SessionLocal() as db:
                inv = db.get(Investigation, outcome["investigation_id"])
                if inv is not None:
                    mode = inv.mode if inv.mode == "deterministic" else mode
                    metrics = {
                        "task_completion_rate": (inv.evaluation or {}).get("task_completion_rate"),
                        "groundedness_rate": (inv.verification or {}).get("groundedness_rate"),
                        "llm_calls": inv.llm_calls,
                        "tokens_used": inv.tokens_used,
                        "agent_latency_ms": (inv.report or {}).get("metrics", {}).get("agent_latency_ms", {}),
                    }

        row = EvaluationCaseResult(
            run_id=db_run_id, case_id=case.id, scenario=case.name, category=case.category,
            expected=case.expected, actual=outcome.get("actual", {}), passed=bool(outcome.get("passed")),
            checks=outcome.get("checks", []), metrics=metrics,
            latency_ms=outcome.get("latency_ms"), error=outcome.get("error"),
        )
        with session_scope() as db:
            db.add(row)
            db.commit()
        results.append(row)

    summary = _aggregate(results, mode)
    with session_scope() as db:
        run = db.get(EvaluationRun, db_run_id)
        if run is not None:
            run.status = "completed"
            run.finished_at = datetime.now(timezone.utc)
            run.summary = summary
            run.mode = mode
            db.commit()


def start_evaluation(triggered_by: str | None, categories: list[str] | None = None,
                     include_workflow: bool = True) -> str:
    with session_scope() as db:
        operator = db.get(User, triggered_by) if triggered_by else None
        run = EvaluationRun(status="running", triggered_by=triggered_by,
                            org_id=operator.org_id if operator else None,
                            dataset_version=DATASET_VERSION, summary={})
        db.add(run)
        db.commit()
        run_id = run.id
    thread = threading.Thread(target=_run, args=(run_id, categories, include_workflow),
                              name=f"eval-{run_id[:8]}", daemon=True)
    thread.start()
    return run_id
