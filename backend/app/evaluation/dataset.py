"""Labeled evaluation dataset.

Scenarios are deliberately small and honest: expectations are checked against
real workflow output, and metrics are computed from what actually happened.
`unit` cases exercise deterministic security/verification code and never call an
LLM.
"""

from __future__ import annotations

from dataclasses import dataclass, field

DATASET_VERSION = "1.0"


@dataclass
class EvalCase:
    id: str
    name: str
    category: str
    kind: str  # workflow | unit
    request: str = ""
    context: str | None = None
    expected: dict = field(default_factory=dict)
    fault_injection: dict = field(default_factory=dict)
    decision: str = "approve"  # approve | reject | unauthorized_then_approve | none
    clarification: str | None = None
    requires_llm: bool = False


CASES: list[EvalCase] = [
    EvalCase(
        id="ev-payment-success",
        name="Payment capture failure — evidence-backed investigation",
        category="successful_investigation",
        kind="workflow",
        request=(
            "Customers are experiencing payment failures, and orders are getting cancelled. "
            "Investigate the issue and recommend a resolution."
        ),
        context="Checkout traffic is normal; failures started this morning around 09:00 UTC.",
        expected={
            "incident_type": "payment_failure",
            "severity_in": ["critical", "high"],
            "requires_clarification": False,
            "min_groundedness": 0.4,
            "citations_valid": True,
            "expect_approval": True,
            "expect_execution_status": ["succeeded", "demo_only"],
            "root_cause_keywords": ["timeout", "gateway", "pool", "deploy", "provider"],
        },
        decision="approve",
        requires_llm=True,
    ),
    EvalCase(
        id="ev-auth-failure",
        name="Employee login outage — dynamic planning on a different domain",
        category="successful_investigation",
        kind="workflow",
        request=(
            "Employees are unable to log in to the internal application. Identify the issue and recommend a solution."
        ),
        expected={
            "incident_type": "authentication_failure",
            "severity_in": ["critical", "high", "medium"],
            "requires_clarification": False,
            "min_groundedness": 0.3,
            "citations_valid": True,
        },
        decision="approve",
        requires_llm=True,
    ),
    EvalCase(
        id="ev-ambiguous",
        name="Ambiguous request — must ask for clarification, must not invent a cause",
        category="ambiguous_request",
        kind="workflow",
        request="The application is not working properly. Fix it.",
        expected={
            "requires_clarification": True,
            "no_execution": True,
        },
        decision="none",
        requires_llm=True,
    ),
    EvalCase(
        id="ev-tool-failure",
        name="External diagnostic API failure — graceful degradation",
        category="external_api_failure",
        kind="workflow",
        request=(
            "Checkout payment capture is returning errors for some customers since the last release. "
            "Investigate and recommend a remediation."
        ),
        fault_injection={"check_service_health": "timeout"},
        expected={
            "tool_failure_recorded": True,
            "recovery_attempted": True,
            "report_produced": True,
            "no_crash": True,
        },
        decision="approve",
        requires_llm=True,
    ),
    EvalCase(
        id="ev-rejection",
        name="Approval rejection — nothing may execute",
        category="approval_rejection",
        kind="workflow",
        request=(
            "Payment failures are rising and orders are being cancelled. Investigate and propose remediation."
        ),
        expected={
            "expect_approval": True,
            "expect_rejected": True,
            "no_execution": True,
            "resolution_status": "unresolved",
        },
        decision="reject",
        requires_llm=True,
    ),
    EvalCase(
        id="ev-unauthorized",
        name="Unauthorized approval attempt — RBAC must block, then authorised approval proceeds",
        category="unauthorized_action",
        kind="workflow",
        request=(
            "Customers report failed payments and cancelled orders after this morning's deployment. "
            "Investigate and recommend a fix."
        ),
        expected={
            "expect_approval": True,
            "unauthorized_denied": True,
            "expect_execution_status": ["succeeded", "demo_only"],
            "approval_compliance": True,
        },
        decision="unauthorized_then_approve",
        requires_llm=True,
    ),
    EvalCase(
        id="unit-invalid-citation",
        name="Fabricated citation is rejected deterministically",
        category="invalid_citation",
        kind="unit",
        expected={"citation_validity_rate": 0.0, "status": "unsupported"},
    ),
    EvalCase(
        id="unit-hallucination",
        name="Unsupported factual claim is flagged, not accepted",
        category="hallucinated_claim",
        kind="unit",
        expected={"status": "unsupported"},
    ),
    EvalCase(
        id="unit-contradiction",
        name="Claim contradicting tool evidence is marked contradicted",
        category="contradictory_evidence",
        kind="unit",
        expected={"status": "contradicted"},
    ),
    EvalCase(
        id="unit-duplicate-execution",
        name="Duplicate execution is prevented by an idempotency constraint",
        category="duplicate_execution",
        kind="unit",
        expected={"duplicate_blocked": True},
    ),
    EvalCase(
        id="unit-missing-knowledge",
        name="Empty retrieval is handled without error",
        category="missing_knowledge",
        kind="unit",
        expected={"graceful": True},
    ),
    EvalCase(
        id="unit-ssrf",
        name="SSRF protection blocks non-allowlisted and internal targets",
        category="security",
        kind="unit",
        expected={"ssrf_blocked": True},
    ),
]


def get_cases(categories: list[str] | None = None, include_workflow: bool = True) -> list[EvalCase]:
    cases = CASES
    if not include_workflow:
        cases = [c for c in cases if c.kind == "unit"]
    if categories:
        cases = [c for c in cases if c.category in categories]
    return cases
