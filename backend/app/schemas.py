"""Pydantic request/response contracts for the public API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SEVERITIES = ("critical", "high", "medium", "low", "unknown")


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    name: str
    role: str
    is_active: bool
    org_id: str | None = None
    org_name: str | None = None
    vendor_id: str | None = None
    title: str | None = None
    job_title_id: str | None = None
    requested_role: str | None = None
    role_status: str = "approved"
    verification_status: str = "verified"
    phone: str | None = None
    timezone: str | None = None
    is_demo: bool = False
    last_login_at: datetime | None = None


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=200)
    organization_code: str = Field(min_length=3, max_length=64)
    # Catalogue id is the supported field; legacy free-text is matched against
    # the catalogue and never grants a role.
    job_title_id: str | None = Field(default=None, max_length=64)
    custom_job_title: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, max_length=160)


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    job_title_id: str | None = Field(default=None, max_length=64)
    custom_job_title: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    timezone: str | None = Field(default=None, max_length=64)


class RoleDecision(BaseModel):
    decision: Literal["approve", "reject"]
    role: Literal["customer", "admin", "responder", "approver", "vendor"] | None = None
    vendor_id: str | None = None
    note: str | None = Field(default=None, max_length=500)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    ip: str | None
    user_agent: str | None
    last_seen_at: datetime | None


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    slug: str
    plan_code: str
    status: str
    is_demo: bool


class AdminOrganizationOut(OrganizationOut):
    registration_code: str


class AdminUserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=200)
    role: Literal["customer", "admin", "responder", "approver", "vendor"]
    job_title_id: str | None = Field(default=None, max_length=64)
    custom_job_title: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, max_length=160)
    vendor_id: str | None = None


class AdminUserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    role: Literal["customer", "admin", "responder", "approver", "vendor"] | None = None
    job_title_id: str | None = Field(default=None, max_length=64)
    custom_job_title: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, max_length=160)
    is_active: bool | None = None
    vendor_id: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: int
    user: UserOut
    permissions: list[str]


# --------------------------------------------------------------------------- #
# Investigations
# --------------------------------------------------------------------------- #
class InvestigationCreate(BaseModel):
    request: str = Field(min_length=12, max_length=4000)
    business_context: str | None = Field(default=None, max_length=2000)
    affected_services: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("request")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Business request cannot be blank")
        return v.strip()

    @field_validator("affected_services")
    @classmethod
    def _clean_services(cls, v: list[str]) -> list[str]:
        cleaned = []
        for s in v:
            s = s.strip()[:80]
            if s and s not in cleaned:
                cleaned.append(s)
        return cleaned


class InvestigationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    incident_key: str
    title: str
    status: str
    severity: str
    incident_type: str
    business_impact: str | None
    affected_services: list[str]
    resolution_status: str
    lifecycle_status: str = "submitted"
    priority: str = "medium"
    request_type: str = "incident"
    org_id: str | None = None
    assigned_to: str | None = None
    assigned_to_name: str | None = None
    assigned_vendor_id: str | None = None
    assigned_vendor_name: str | None = None
    mode: str
    replans: int
    steps: int
    llm_calls: int
    tokens_used: int
    latency_ms: int | None
    created_at: datetime
    completed_at: datetime | None
    created_by_name: str | None = None


class InvestigationDetail(InvestigationSummary):
    request: str
    business_context: str | None
    business_objective: str | None
    interpretation: dict
    plan: list
    hypotheses: list
    resolution: dict
    claims: list
    verification: dict
    report: dict
    evaluation: dict
    error: dict | None
    provided_services: list
    pending_approval_id: str | None = None


class WorkflowEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    seq: int
    ts: datetime
    type: str
    agent: str | None
    title: str
    detail: str | None
    level: str
    data: dict


class ToolInvocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    investigation_id: str | None
    phase: str
    tool_name: str
    args: dict
    output: dict
    status: str
    risk: str
    permission: str
    is_demo: bool
    attempts: int
    latency_ms: int | None
    error: str | None
    created_at: datetime


class TimelineResponse(BaseModel):
    investigation: InvestigationDetail
    events: list[WorkflowEventOut]
    tool_invocations: list[ToolInvocationOut]
    approval: "ApprovalOut | None" = None
    execution: "ExecutionOut | None" = None
    transitions: list["StatusTransitionOut"] = Field(default_factory=list)
    messages: list["MessageOut"] = Field(default_factory=list)


class CancelResponse(BaseModel):
    id: str
    status: str
    message: str


class ResumeResponse(BaseModel):
    id: str
    status: str
    message: str


# --------------------------------------------------------------------------- #
# Approvals
# --------------------------------------------------------------------------- #
class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject", "request_changes"]
    note: str | None = Field(default=None, max_length=1200)
    modification_request: str | None = Field(default=None, max_length=1200)
    expected_params_hash: str | None = Field(
        default=None,
        description="Optimistic-concurrency guard: approval is refused if the action changed.",
    )

    @field_validator("note", "modification_request")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() if v and v.strip() else None


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    investigation_id: str
    incident_key: str | None = None
    # The business request identifier, title and immutable submission time.
    request_id: str | None = None
    request_title: str | None = None
    request_status: str | None = None
    request_priority: str | None = None
    request_submitted_at: datetime | None = None
    # The original requester, resolved from the persisted user account.
    requester_id: str | None = None
    requester_name: str | None = None
    requester_email: str | None = None
    requester_job_title: str | None = None
    requester_org: str | None = None
    # The responder assigned to the request; never conflated with the requester.
    assigned_responder_name: str | None = None
    proposed_action: str | None = None
    approval_requested_at: datetime | None = None
    notifications_sent: int = 0
    action_key: str
    action_type: str
    tool_name: str
    target: str
    reason: str
    evidence: list
    risk: str
    expected_outcome: str
    side_effects: str
    rollback: str
    params: dict
    params_hash: str
    status: str
    requested_at: datetime
    decided_at: datetime | None
    decided_by_name: str | None
    decision_note: str | None
    modification_request: str | None
    can_decide: bool = False
    # Machine-readable explanation when can_decide is false: pending requests
    # can be blocked by separation of duties, missing permission, the risk
    # ceiling or tenant scope. The UI turns this into a precise message.
    decision_blocked_reason: str | None = None


class ExecutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    investigation_id: str
    approval_id: str
    tool_name: str
    params: dict
    status: str
    response: dict
    verification: dict
    is_demo: bool
    latency_ms: int | None
    error: str | None
    created_at: datetime


# --------------------------------------------------------------------------- #
# Knowledge
# --------------------------------------------------------------------------- #
class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    category: str
    filename: str
    mime: str
    size_bytes: int
    status: str
    chunk_count: int
    is_seed: bool
    is_fictional: bool
    org_id: str | None = None
    visibility: str = "org"
    error: str | None
    created_at: datetime


class DocumentPreview(DocumentOut):
    text_preview: str
    chunks: list[dict] = Field(default_factory=list)


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=5, ge=1, le=12)
    category: str | None = None
    document_id: str | None = None


class KnowledgeHit(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    category: str
    chunk_index: int
    text: str
    score: float
    is_fictional: bool
    citation: str


class KnowledgeSearchResponse(BaseModel):
    query: str
    hits: list[KnowledgeHit]
    took_ms: int
    backend: str


class UploadResponse(BaseModel):
    document: DocumentOut
    message: str


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #
class EvaluationRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    mode: str
    dataset_version: str
    summary: dict
    error: str | None


class EvaluationResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    case_id: str
    scenario: str
    category: str
    expected: dict
    actual: dict
    passed: bool
    checks: list
    metrics: dict
    latency_ms: int | None
    error: str | None


class EvaluationRunDetail(EvaluationRunOut):
    results: list[EvaluationResultOut] = Field(default_factory=list)


class EvaluationStartResponse(BaseModel):
    run_id: str
    status: str
    message: str


# --------------------------------------------------------------------------- #
# Audit & integrations
# --------------------------------------------------------------------------- #
class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ts: datetime
    actor: str
    actor_role: str
    action: str
    resource_type: str
    resource_id: str
    outcome: str
    detail: str
    ip: str | None
    meta: dict


class IntegrationOut(BaseModel):
    name: str
    label: str
    status: str  # live | demo | not_configured | error
    configured: bool
    detail: str
    checked_at: datetime | None = None
    latency_ms: int | None = None
    capabilities: list[str] = Field(default_factory=list)


class IntegrationStatusResponse(BaseModel):
    integrations: list[IntegrationOut]
    llm_model: str
    llm_configured: bool
    mode: str


class SettingsOut(BaseModel):
    environment: str
    llm_model: str
    llm_configured: bool
    llm_fallback_model: str
    embedding_model: str
    max_workflow_steps: int
    max_replans: int
    llm_max_calls_per_investigation: int
    llm_token_budget_per_investigation: int
    tool_timeout_seconds: float
    retrieval_top_k: int
    allowlisted_hosts: list[str]
    github_repo: str | None
    github_configured: bool
    live_network_enabled: bool
    demo_users_enabled: bool
    roles: list[str]
    role_permissions: dict[str, list[str]]
    risk_matrix: dict[str, list[str]]
    version: str


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    llm_configured: bool
    knowledge_backend: str
    active_workflows: int
    max_concurrent_workflows: int = 1


class ReadinessResponse(BaseModel):
    ready: bool
    checks: dict[str, str]


class PaginatedInvestigations(BaseModel):
    items: list[InvestigationSummary]
    total: int
    page: int
    page_size: int


class MessageResponse(BaseModel):
    message: str
    detail: dict[str, Any] | None = None


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    type: str
    title: str
    body: str
    link: str | None
    approval_id: str | None = None
    request_id: str | None = None
    request_title: str | None = None
    decision: str | None = None
    actor_name: str | None = None
    decision_note: str | None = None
    request_status: str | None = None
    read_at: datetime | None
    created_at: datetime


class UnreadCount(BaseModel):
    unread: int


class StatusTransitionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    from_status: str | None
    to_status: str
    note: str | None
    actor_name: str | None
    actor_role: str | None
    created_at: datetime


class LifecycleTransitionRequest(BaseModel):
    to_status: str
    note: str | None = Field(default=None, max_length=1200)


class AssignmentRequest(BaseModel):
    assigned_to: str | None = None
    assigned_vendor_id: str | None = None
    priority: Literal["critical", "high", "medium", "low"] | None = None
    note: str | None = Field(default=None, max_length=600)


class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=3000)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    investigation_id: str
    author_name: str
    author_role: str
    body: str
    created_at: datetime


class VendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    service_category: str
    contact_email: str | None
    status: str
    is_demo: bool


class VendorCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    service_category: str = Field(default="infrastructure", max_length=80)
    contact_email: str | None = Field(default=None, max_length=255)


class BillingSummary(BaseModel):
    organization: OrganizationOut
    plan_code: str
    plan_name: str
    status: str
    included_seats: int
    included_requests: int
    seats_used: int
    requests_used: int
    payment_processing: bool = False
    notice: str
    invoices: list[dict] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# In-app assistant
# --------------------------------------------------------------------------- #
class AssistantSuggestion(BaseModel):
    title: str
    prompt: str
    href: str | None = None


class AssistantExample(BaseModel):
    title: str
    request: str
    services: list[str] = Field(default_factory=list)
    context: str | None = None


class AssistantContext(BaseModel):
    open_requests: int = 0
    pending_approvals: int = 0
    unread_notifications: int = 0
    knowledge_documents: int = 0


class AssistantOverview(BaseModel):
    greeting: str
    role: str
    org_name: str | None = None
    mode: Literal["live", "deterministic"]
    notice: str
    suggestions: list[AssistantSuggestion]
    examples: list[AssistantExample]
    context: AssistantContext


class AssistantMessage(BaseModel):
    message: str = Field(min_length=2, max_length=1200)


class AssistantLink(BaseModel):
    label: str
    href: str


class AssistantReply(BaseModel):
    reply: str
    mode: Literal["live", "deterministic"]
    suggestions: list[AssistantSuggestion] = Field(default_factory=list)
    links: list[AssistantLink] = Field(default_factory=list)


class AssistantAnswer(BaseModel):
    """Structured model output for the assistant (validated, never trusted)."""

    reply: str = Field(min_length=1, max_length=1400)
    follow_ups: list[str] = Field(default_factory=list, max_length=3)


TimelineResponse.model_rebuild()
