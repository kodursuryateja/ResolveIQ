"""Validated structured-output schemas used by every runtime agent.

These are enforced twice: Gemini structured outputs validate against them, and
the graph validates again on receipt.  Invalid model output is a handled
failure, never a silent pass-through.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["critical", "high", "medium", "low"]
IncidentType = Literal[
    "payment_failure",
    "authentication_failure",
    "database_connectivity",
    "api_outage",
    "performance_degradation",
    "deployment_regression",
    "network_issue",
    "unknown",
]
TaskAgent = Literal["knowledge", "diagnostic", "rca", "resolution", "verification"]


class Interpretation(BaseModel):
    """Agent 1 — business interpretation."""

    title: str = Field(description="Short incident title, max 90 chars")
    incident_type: IncidentType
    severity: Severity
    severity_rationale: str = Field(description="Why this severity, referencing business impact")
    business_objective: str
    business_impact: str
    affected_services: list[str] = Field(default_factory=list)
    stakeholders: list[str] = Field(default_factory=list)
    key_symptoms: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    requires_clarification: bool = False
    clarification_question: str | None = None


class PlanTask(BaseModel):
    id: str
    title: str
    description: str
    agent: TaskAgent
    depends_on: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    knowledge_query: str | None = None
    success_criteria: str


class Plan(BaseModel):
    """Agent 2 — investigation planning."""

    strategy: str
    tasks: list[PlanTask]
    rationale: str
    stop_conditions: list[str] = Field(default_factory=list)


class Hypothesis(BaseModel):
    id: str
    statement: str
    category: str
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    next_check: str | None = None


class Analysis(BaseModel):
    """Agent 5 — root-cause analysis."""

    hypotheses: list[Hypothesis]
    primary_hypothesis_id: str | None = None
    evidence_sufficient: bool
    contradictions: list[str] = Field(default_factory=list)
    additional_investigation: list[str] = Field(default_factory=list)
    needs_more_evidence: bool = False


class ProposedAction(BaseModel):
    action_type: Literal["create_github_issue", "recheck_service_health"]
    title: str
    target: str = Field(description="Repository (owner/repo) or allowlisted service URL")
    body: str = Field(default="", description="Issue body or recheck rationale")
    labels: list[str] = Field(default_factory=list)
    risk: Literal["low", "medium", "high"] = "medium"


class RemediationStep(BaseModel):
    order: int
    title: str
    description: str
    owner: str = "on-call engineer"
    risk: Literal["low", "medium", "high"] = "medium"
    verification: str


class Resolution(BaseModel):
    """Agent 6 — remediation plan."""

    summary: str
    immediate_mitigation: list[RemediationStep]
    permanent_fix: list[RemediationStep]
    prerequisites: list[str] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)
    rollback_plan: str = ""
    expected_outcome: str = ""
    proposed_action: ProposedAction | None = None


class Claim(BaseModel):
    id: str
    text: str
    claim_type: Literal["fact", "inference", "recommendation"]
    evidence_ids: list[str] = Field(default_factory=list)


class ClaimSet(BaseModel):
    """Agent 7 input — factual claims extracted from the findings."""

    claims: list[Claim]


class ClaimVerification(BaseModel):
    claim_id: str
    text: str
    claim_type: str
    status: Literal["supported", "unsupported", "contradicted", "insufficient_evidence"]
    evidence_ids: list[str]
    reason: str
    overlap_score: float = 0.0


class ReportNarrative(BaseModel):
    """Agent 9 — narrative sections of the final report."""

    executive_summary: str
    technical_summary: str
    root_cause_statement: str
    resolution_status_statement: str
    remaining_risks: list[str]
    recommended_next_steps: list[str]
    confidence_statement: str
