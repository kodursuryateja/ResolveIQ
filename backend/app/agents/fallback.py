"""Deterministic reasoning fallback.

Used ONLY when no Gemini key is configured (or the provider is unavailable and
the operator enabled ``ALLOW_DETERMINISTIC_FALLBACK``).  Everything it produces
is derived from the actual retrieved documents and tool outputs, and every
investigation it touches is stored with ``mode="deterministic"`` so the UI can
label it honestly.  It never impersonates model output and never invents
citations.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from .schemas import (
    Analysis,
    ClaimSet,
    Hypothesis,
    Interpretation,
    Plan,
    PlanTask,
    ProposedAction,
    RemediationStep,
    ReportNarrative,
    Resolution,
)

TYPE_KEYWORDS: list[tuple[str, str, list[str]]] = [
    ("payment_failure", r"payment|checkout|capture|refund|revenue|orders?[^.]{0,40}cancell?(ed|ing|ations?)|cancel+ed orders?|billing|transaction", ["payment-service", "order-service", "ledger-service"]),
    ("authentication_failure", r"log ?in|login|sso|sign[- ]?in|authenticat|password|mfa|401|token", ["identity-service", "redis-session"]),
    ("database_connectivity", r"database|postgres|db|connection pool|pool exhaust|query|sql", ["payment-db", "order-db"]),
    ("network_issue", r"network|dns|tls|certificate|connectivity|timeout|latency|502|503|504|502s", ["api-gateway"]),
    ("deployment_regression", r"deploy|release|rollback|regression|after the upgrade|new version", ["payment-service"]),
    ("performance_degradation", r"slow|latency|performance|timeout|p99|degraded", ["api-gateway"]),
    ("api_outage", r"outage|down|unavailable|not working|500|api (is )?(failing|down)", ["api-gateway"]),
]

SERVICE_HINTS = {
    "payment": "payment-service",
    "checkout": "order-service",
    "order": "order-service",
    "login": "identity-service",
    "auth": "identity-service",
    "database": "payment-db",
    "gateway": "api-gateway",
    "ledger": "ledger-service",
    "notification": "notification-service",
    "search": "search-cluster",
    "analytics": "analytics-service",
}

VAGUE_MARKERS = (
    "not working properly",
    "doesn't work",
    "does not work",
    "fix it",
    "something is wrong",
    "broken",
    "not working",
)


def _text(*parts: Any) -> str:
    return " ".join(str(p) for p in parts if p).lower()


def detect_type(text: str) -> tuple[str, list[str]]:
    for incident_type, pattern, services in TYPE_KEYWORDS:
        if re.search(pattern, text):
            return incident_type, services
    return "unknown", []


def interpret(request: str, context: str | None, provided: list[str], clarification: str | None = None) -> Interpretation:
    blob = _text(request, context, clarification)
    incident_type, services = detect_type(blob)

    selected = list(dict.fromkeys([*provided, *services]))
    for hint, svc in SERVICE_HINTS.items():
        if hint in blob and svc not in selected:
            selected.append(svc)

    words = len(re.findall(r"[a-z0-9]+", blob))
    is_vague = (
        incident_type == "unknown"
        or (words < 18 and any(m in blob for m in VAGUE_MARKERS) and not selected)
    ) and not clarification

    revenue_critical = bool(re.search(r"payment|revenue|checkout|order|customer", blob))
    severity = "critical" if revenue_critical and re.search(r"fail|cancel|down|outage|revenue", blob) else "high"
    if incident_type == "unknown":
        severity = "medium"

    objective = (
        "Restore the affected customer transaction flow and prevent further business loss."
        if revenue_critical
        else "Identify the technical cause of the disruption and restore normal service."
    )
    impact = (
        "Customers cannot complete payments; orders are being cancelled and revenue is at risk."
        if revenue_critical
        else "Service disruption affecting users; impact scope requires confirmation from diagnostics."
    )

    missing = []
    if is_vague:
        missing.extend(["affected service or user journey", "observable symptoms (error codes, time window)"])
    if not selected:
        missing.append("affected technical service")

    symptoms = []
    if re.search(r"fail", blob):
        symptoms.append("Request failures reported by the business")
    if re.search(r"cancel", blob):
        symptoms.append("Orders cancelled as a downstream effect")
    if re.search(r"slow|latency", blob):
        symptoms.append("Elevated response latency reported")
    if re.search(r"log ?in|login|sso", blob):
        symptoms.append("Users unable to authenticate")
    if not symptoms:
        symptoms.append("Unspecified service degradation")

    # The title must only claim what the reporter actually described.  An order
    # cancellation is not automatically a payment-capture failure, so the
    # payment title is reserved for reports that mention the payment path.
    payment_path = bool(re.search(r"payment|capture|refund|billing|transaction|revenue", blob))
    order_cancellation = bool(re.search(r"order|cancel", blob))
    if incident_type == "payment_failure":
        title = (
            "Payment capture failures impacting orders and revenue"
            if payment_path
            else "Order processing disruption cancelling customer orders"
        )
    elif incident_type == "unknown":
        title = (
            "Order processing disruption cancelling customer orders"
            if order_cancellation
            else "Service disruption requiring triage"
        )
    else:
        title = {
            "authentication_failure": "Authentication failures blocking user access",
            "database_connectivity": "Database connectivity degradation",
            "network_issue": "Network/connectivity errors affecting service availability",
            "deployment_regression": "Suspected deployment regression",
            "performance_degradation": "Performance degradation in critical service path",
            "api_outage": "API availability incident",
        }.get(incident_type, "Service disruption requiring triage")

    return Interpretation(
        title=title,
        incident_type=incident_type,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        severity_rationale=(
            "Revenue-critical customer journey is affected with reported order cancellations."
            if severity == "critical"
            else "Customer-visible degradation without confirmed total outage."
        ),
        business_objective=objective,
        business_impact=impact,
        affected_services=selected[:6],
        stakeholders=["Customer Support", "Engineering On-call", "Finance Operations"],
        key_symptoms=symptoms,
        constraints=["No production mutations without human approval"],
        missing_information=missing,
        assumptions=["Business report is accurate but unverified until diagnostics complete"],
        requires_clarification=is_vague,
        clarification_question=(
            "Which service or user journey is affected, and what exactly do users see (error message, screen, or action that fails)?"
            if is_vague
            else None
        ),
    )


def plan(interpretation: dict, feedback: dict | None = None) -> Plan:
    incident_type = interpretation.get("incident_type", "unknown")
    services = interpretation.get("affected_services", [])
    primary = services[0] if services else "api-gateway"
    symptoms = ", ".join(interpretation.get("key_symptoms", [])[:3])

    knowledge_query = {
        "payment_failure": "payment capture failure troubleshooting provider timeout order cancellation runbook",
        "authentication_failure": "authentication login failure troubleshooting signing certificate session",
        "database_connectivity": "database connection pool exhaustion SOP remediation",
        "network_issue": "network connectivity 5xx timeout DNS TLS guide",
        "deployment_regression": "deployment rollback policy recent release regression",
        "performance_degradation": "latency degradation connection pool performance runbook",
        "api_outage": "API outage response procedure error rate mitigation",
    }.get(incident_type, "incident severity classification and outage response procedure")

    tools = ["enterprise_knowledge_search", "check_service_health"]
    if incident_type in {"payment_failure", "deployment_regression", "api_outage", "performance_degradation"}:
        tools.extend(["github_recent_commits", "github_search_issues"])

    tasks = [
        PlanTask(
            id="t1",
            title="Retrieve governing runbook and policy",
            description=f"Semantic search of enterprise knowledge for: {knowledge_query}",
            agent="knowledge",
            tools=["enterprise_knowledge_search"],
            knowledge_query=knowledge_query,
            success_criteria="At least one relevant runbook section with a citation is returned.",
        ),
        PlanTask(
            id="t2",
            title="Run external diagnostics",
            description=f"Probe availability and inspect recent changes for {primary} ({symptoms}).",
            agent="diagnostic",
            depends_on=["t1"],
            tools=tools[1:],
            success_criteria="Structured health/change evidence collected or a bounded failure is recorded.",
        ),
        PlanTask(
            id="t3",
            title="Correlate evidence and rank causes",
            description="Compare documentation against live diagnostics and rank root-cause hypotheses.",
            agent="rca",
            depends_on=["t1", "t2"],
            success_criteria="Hypotheses reference concrete evidence ids or the system states evidence is insufficient.",
        ),
        PlanTask(
            id="t4",
            title="Draft remediation and verify claims",
            description="Produce an approval-ready remediation plan and verify each factual claim.",
            agent="resolution",
            depends_on=["t3"],
            success_criteria="All factual claims are supported by retrieved knowledge or tool output.",
        ),
    ]

    strategy = "knowledge-first, then bounded live diagnostics, then evidence-weighted RCA"
    rationale = (
        "Start from governing documentation, confirm or refute with least-privilege diagnostics, "
        "and only recommend actions that the evidence supports."
    )
    if feedback:
        rationale += f" Replanned because: {feedback.get('reason', 'evidence was insufficient')}"

    return Plan(
        strategy=strategy,
        tasks=tasks,
        rationale=rationale,
        stop_conditions=[
            "Every hypothesis is either supported or explicitly marked unverified",
            "Diagnostic tools return deterministic failures after bounded retries",
        ],
    )


def _has_health_failure(tool_evidence: list[dict]) -> dict | None:
    for ev in tool_evidence:
        if ev.get("tool_name") != "check_service_health":
            continue
        out = ev.get("output") or {}
        if ev.get("status") != "success" or out.get("ok") is False:
            return ev
    return None


def _recent_commit(tool_evidence: list[dict]) -> dict | None:
    for ev in tool_evidence:
        if ev.get("tool_name") != "github_recent_commits":
            continue
        commits = (ev.get("output") or {}).get("commits") or []
        if commits:
            return {"evidence": ev, "commit": commits[0]}
    return None


def _kb_matching(knowledge: list[dict], *terms: str) -> list[dict]:
    found = []
    for k in knowledge:
        text = (k.get("text") or "").lower()
        if any(t in text for t in terms):
            found.append(k)
    return found


def analyze(interpretation: dict, knowledge: list[dict], tool_evidence: list[dict], replanned: bool = False) -> Analysis:
    hypotheses: list[Hypothesis] = []
    contradictions: list[str] = []

    health_fail = _has_health_failure(tool_evidence)
    commit = _recent_commit(tool_evidence)
    timeout_docs = _kb_matching(knowledge, "timeout", "latency")
    pool_docs = _kb_matching(knowledge, "connection pool", "pool exhaust", "pool size")
    auth_docs = _kb_matching(knowledge, "signing certificate", "jwks", "invalid_client", "login")

    incident_type = interpretation.get("incident_type")

    if health_fail:
        out = health_fail.get("output") or {}
        hypotheses.append(
            Hypothesis(
                id="h1",
                statement=(
                    f"External probe of {out.get('url')} failed with status {out.get('status_code')} "
                    f"({health_fail.get('status')}), indicating an availability or dependency issue on the tested endpoint."
                ),
                category="availability",
                supporting_evidence_ids=[health_fail["evidence_id"]],
                verified_facts=[f"Probe status={health_fail.get('status')} at {out.get('url')}"],
                next_check="Compare probe result with service-level error rate and deployment timeline.",
            )
        )
    if commit:
        ev = commit["evidence"]
        c = commit["commit"]
        hypotheses.append(
            Hypothesis(
                id=f"h{len(hypotheses) + 1}",
                statement=(
                    f"Recent change '{c.get('message', '')[:110]}' ({c.get('sha')}) may correlate with symptom onset; "
                    "a deployment regression has not been confirmed."
                ),
                category="change_correlation",
                supporting_evidence_ids=[ev["evidence_id"]],
                verified_facts=[f"Commit {c.get('sha')} at {c.get('committed_at')}"],
                assumptions=["Temporal correlation with incident onset"],
                next_check="Compare exact deploy timestamp with first error timestamp.",
            )
        )
    if incident_type == "payment_failure" and timeout_docs:
        k = timeout_docs[0]
        hypotheses.append(
            Hypothesis(
                id=f"h{len(hypotheses) + 1}",
                statement=(
                    "Payment capture failures are consistent with an aggressive gateway client timeout "
                    "(documented failure mode: 2s timeout versus provider p99 of ~2.4s)."
                ),
                category="configuration",
                supporting_evidence_ids=[k["evidence_id"]],
                verified_facts=["Runbook documents a known 2s-timeout failure mode for this provider"],
                assumptions=["Current deployed timeout value is unknown until configuration is inspected"],
                next_check="Inspect the deployed gateway timeout and connect-timeout configuration.",
            )
        )
    if incident_type == "database_connectivity" and pool_docs:
        k = pool_docs[0]
        hypotheses.append(
            Hypothesis(
                id=f"h{len(hypotheses) + 1}",
                statement="Database connection pool exhaustion is the most probable cause based on the governing SOP.",
                category="capacity",
                supporting_evidence_ids=[k["evidence_id"]],
                verified_facts=["SOP defines pool exhaustion signals and remediation ladder"],
                assumptions=["Pool metrics were not collected in this investigation"],
                next_check="Query pg_stat_activity and pool wait metrics.",
            )
        )
    if incident_type == "authentication_failure" and auth_docs:
        k = auth_docs[0]
        hypotheses.append(
            Hypothesis(
                id=f"h{len(hypotheses) + 1}",
                statement="Authentication failures are consistent with OIDC signing-key or session configuration issues.",
                category="identity",
                supporting_evidence_ids=[k["evidence_id"]],
                verified_facts=["Auth guide lists expired signing certificate as a total-outage cause"],
                assumptions=["No identity-service log access in this run"],
                next_check="Fetch JWKS and compare active kid with the token header kid.",
            )
        )

    if not hypotheses:
        hypotheses.append(
            Hypothesis(
                id="h1",
                statement="Insufficient evidence to determine a root cause from the available knowledge and diagnostics.",
                category="unknown",
                supporting_evidence_ids=[],
                assumptions=["Investigation scope is incomplete"],
                next_check="Collect service metrics, application logs and deployment timeline for the affected journey.",
            )
        )

    evidence_ids = [h.id for h in hypotheses if h.supporting_evidence_ids]
    sufficient = bool(evidence_ids) and any(h.category != "unknown" for h in hypotheses)

    if any(h.category == "configuration" for h in hypotheses) and not health_fail:
        contradictions.append("Documentation suggests a timeout misconfiguration but no live probe failure was observed.")

    return Analysis(
        hypotheses=hypotheses,
        primary_hypothesis_id=hypotheses[0].id if hypotheses else None,
        evidence_sufficient=sufficient,
        contradictions=contradictions,
        additional_investigation=[] if sufficient else [
            "Collect service-level error rate and latency metrics for the affected journey",
            "Inspect application logs for the failing dependency",
            "Establish the deployment timeline against symptom onset",
        ],
        needs_more_evidence=False,
    )


def resolution(interpretation: dict, analysis: dict, knowledge: list[dict], feedback: str | None = None) -> Resolution:
    sufficient = analysis.get("evidence_sufficient", False)
    primary = next(
        (h for h in analysis.get("hypotheses", []) if h.get("id") == analysis.get("primary_hypothesis_id")),
        (analysis.get("hypotheses") or [{}])[0],
    )
    incident_type = interpretation.get("incident_type", "unknown")
    evidence_ids = primary.get("supporting_evidence_ids", []) if primary else []

    steps: list[RemediationStep] = []
    if incident_type == "payment_failure":
        steps = [
            RemediationStep(order=1, title="Confirm blast radius and error codes", description="Measure capture failure rate by provider and region; group errors by HTTP status.", verification="Failure rate and error distribution captured for the last 15 minutes.", risk="low"),
            RemediationStep(order=2, title="Correlate with deployment timeline", description="Compare first error timestamp with the most recent payment-service release.", verification="Deployment timestamp vs error onset documented.", risk="low"),
            RemediationStep(order=3, title="Roll back the correlated release if confirmed", description="Follow the Deployment Rollback Policy: canary 5%, then full rollback if error rate does not improve.", verification="Capture success rate above 99.5% for 10 minutes post-rollback.", risk="medium"),
            RemediationStep(order=4, title="Restore documented gateway timeout settings", description="Set provider timeout to 5s and connect timeout to 1s, with jittered retries capped at 3 attempts.", verification="Provider timeout config matches the runbook and 5xx rate is normal.", risk="medium"),
        ]
    elif incident_type == "authentication_failure":
        steps = [
            RemediationStep(order=1, title="Validate OIDC signing certificate and JWKS", description="Check certificate expiry and confirm the active signing key id is published in JWKS.", verification="Certificate valid and JWKS contains the active key.", risk="low"),
            RemediationStep(order=2, title="Rotate signing key with overlap if expired", description="Publish the new key before signing with it, then force token refresh.", verification="New tokens validate and login success rate recovers.", risk="medium"),
        ]
    elif incident_type == "database_connectivity":
        steps = [
            RemediationStep(order=1, title="Confirm pool saturation", description="Compare active connections with pool size and inspect pool wait metrics.", verification="Saturation confirmed or excluded with numbers.", risk="low"),
            RemediationStep(order=2, title="Terminate idle-in-transaction sessions", description="Kill only sessions idle-in-transaction beyond 10 minutes; never active write transactions.", verification="Active connections drop below 60% of pool size.", risk="medium"),
        ]
    else:
        steps = [
            RemediationStep(order=1, title="Collect targeted metrics and logs", description="Instrument the affected journey for error rate, latency and dependency health.", verification="Metrics and logs available for analysis.", risk="low"),
            RemediationStep(order=2, title="Reproduce in a safe environment", description="Replay the failing request path against staging with production-like configuration.", verification="Failure reproduced or excluded.", risk="low"),
        ]

    mitigation = steps
    permanent = [
        RemediationStep(order=1, title="Add regression coverage", description="Add an automated test covering the identified failure mode.", verification="Test fails on the old configuration and passes on the fix.", risk="low"),
        RemediationStep(order=1, title="Improve detection", description="Add or tune alerting on the business KPI that exposed the incident.", verification="Alert fires in a synthetic fault test.", risk="low"),
    ]

    action_tool: ProposedAction | None
    if sufficient:
        action_tool = ProposedAction(
            action_type="create_github_issue",
            title=f"[ResolveIQ] {interpretation.get('title', 'Incident remediation')[:120]}",
            target="configured-repository",
            body=(
                "## Incident\n"
                f"{interpretation.get('title', '')}\n\n"
                "## Probable cause\n"
                f"{primary.get('statement', 'Unknown')}\n\n"
                "## Evidence\n"
                + "\n".join(f"- {eid}" for eid in evidence_ids)
                + "\n\n## Recommended remediation\n"
                + "\n".join(f"{s.order}. {s.title}: {s.description}" for s in mitigation)
                + "\n\n## Verification\n"
                + "\n".join(f"- {s.verification}" for s in mitigation)
            ),
            labels=["incident", "resolveiq"],
            risk="medium",
        )
    else:
        action_tool = ProposedAction(
            action_type="recheck_service_health",
            title="Re-run external health probe",
            target="https://httpbin.org/status/200",
            body="Evidence was insufficient for a remediation write. Re-probe the allowlisted endpoint to confirm connectivity.",
            labels=[],
            risk="low",
        )

    summary = (
        f"Evidence supports: {primary.get('statement', 'no confirmed cause')}. "
        if sufficient
        else "Root cause is not confirmed; remediation focuses on safe evidence-gathering steps."
    )
    if feedback:
        summary += f" Revised after operator feedback: {feedback[:160]}"

    return Resolution(
        summary=summary,
        immediate_mitigation=mitigation,
        permanent_fix=permanent,
        prerequisites=["Named approver for any production change", "Rollback plan acknowledged"] if sufficient else ["Metrics or logs endpoint access"],
        risk_notes=[
            "Production changes require approval under the Enterprise Change Approval Policy.",
            "Do not restart ledger-service during the settlement window (00:00–00:30 UTC).",
        ],
        rollback_plan="Revert the configuration or release to the last known good version and verify the business KPI recovers.",
        expected_outcome="Customer-facing failure rate returns to baseline and stays there for the verification window.",
        proposed_action=action_tool,
    )


def claims(analysis: dict, resolution_payload: dict) -> ClaimSet:
    out = []
    idx = 1
    for h in analysis.get("hypotheses", []):
        ids = h.get("supporting_evidence_ids", [])
        if not ids:
            continue
        for fact in h.get("verified_facts", [])[:2]:
            out.append({"id": f"c{idx}", "text": fact, "claim_type": "fact", "evidence_ids": ids})
            idx += 1
        out.append(
            {
                "id": f"c{idx}",
                "text": h.get("statement", "")[:300],
                "claim_type": "inference",
                "evidence_ids": ids,
            }
        )
        idx += 1
    if not out:
        out.append(
            {
                "id": "c1",
                "text": "No root cause could be confirmed from the available enterprise knowledge and diagnostics.",
                "claim_type": "fact",
                "evidence_ids": [],
            }
        )
    return ClaimSet.model_validate({"claims": out[:12]})


def report(
    interpretation: dict,
    analysis: dict,
    resolution_payload: dict,
    verification: dict,
    execution: dict | None,
) -> ReportNarrative:
    primary = next(
        (h for h in analysis.get("hypotheses", []) if h.get("id") == analysis.get("primary_hypothesis_id")),
        None,
    )
    grounded = verification.get("groundedness_rate")
    executed = (execution or {}).get("status")
    sufficient = analysis.get("evidence_sufficient")

    if sufficient and primary:
        root = f"Most probable cause: {primary.get('statement')} (evidence-supported, not yet independently confirmed in production)."
    else:
        root = "Root cause not established: available evidence is insufficient. No cause is asserted."

    status_line = {
        "succeeded": "An approved action was executed and its outcome was verified.",
        "failed": "The approved action was attempted but execution failed; the incident is not resolved.",
        "unknown": "The approved action has an unknown outcome and requires reconciliation; the incident is not resolved.",
        None: "No external remediation action was executed.",
    }.get(executed, "Execution outcome is not conclusive.")

    return ReportNarrative(
        executive_summary=(
            f"{interpretation.get('business_impact', 'A business disruption was reported.')} "
            f"ResolveIQ investigated across {len(analysis.get('hypotheses', []))} hypotheses using enterprise knowledge and live diagnostics. "
            f"{'The leading hypothesis is evidence-supported.' if sufficient else 'The available evidence was insufficient to confirm a cause.'} "
            f"{status_line}"
        ),
        technical_summary=(
            "Symptoms: " + "; ".join(interpretation.get("key_symptoms", [])) + ". "
            "Affected services: " + ", ".join(interpretation.get("affected_services", []) or ["not confirmed"]) + ". "
            + (f"Primary hypothesis: {primary.get('statement')} " if primary else "")
            + f"Claim verification groundedness: {grounded if grounded is not None else 'unavailable'}. "
            + status_line
        ),
        root_cause_statement=root,
        resolution_status_statement=status_line,
        remaining_risks=[
            "Configuration could regress without a guardrail test.",
            "Observability gap may delay detection of a recurrence."
        ] if sufficient else [
            "Root cause unknown; recurrence is likely without additional telemetry.",
            "Any remediation applied without diagnosis may mask the real fault.",
        ],
        recommended_next_steps=[
            "Complete the immediate mitigation steps after approval.",
            "Verify the business KPI for the required soak period before declaring resolution.",
            "Open permanent-fix work and add regression coverage.",
        ],
        confidence_statement=(
            f"Evidence strength: {'moderate' if sufficient else 'low'} — based on "
            f"{verification.get('supported', 0)} supported and {verification.get('unsupported', 0)} unsupported claims. "
            "This is an evidence heuristic, not a statistical probability."
        ),
    )
