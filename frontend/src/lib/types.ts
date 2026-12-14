export type Severity = "critical" | "high" | "medium" | "low" | "unknown";
export type Role = "customer" | "admin" | "responder" | "approver" | "vendor";

export type LifecycleStatus =
  | "submitted"
  | "triaged"
  | "in_progress"
  | "awaiting_customer"
  | "awaiting_approval"
  | "resolved"
  | "closed"
  | "failed"
  | "escalated";

export interface Organization {
  id: string;
  name: string;
  slug: string;
  plan_code: string;
  status: string;
  is_demo: boolean;
}

export interface AdminOrganization extends Organization {
  registration_code: string;
}

export type WorkflowStatus =
  | "created"
  | "interpreting"
  | "planning"
  | "investigating"
  | "analyzing"
  | "resolving"
  | "verifying"
  | "awaiting_approval"
  | "awaiting_clarification"
  | "needs_clarification"
  | "approved"
  | "rejected"
  | "executing"
  | "reporting"
  | "completed"
  | "partially_completed"
  | "failed"
  | "cancelled";

export type RoleStatus = "approved" | "pending" | "rejected";

export interface User {
  id: string;
  email: string;
  name: string;
  role: Role;
  is_active: boolean;
  org_id?: string | null;
  org_name?: string | null;
  vendor_id?: string | null;
  title?: string | null;
  job_title_id?: string | null;
  requested_role?: string | null;
  role_status?: RoleStatus;
  verification_status?: string | null;
  phone?: string | null;
  timezone?: string | null;
  is_demo?: boolean;
  last_login_at?: string | null;
}

export interface JobTitle {
  id: string;
  title: string;
  group: string;
  requested_role: Role;
  requested_role_label: string;
  responsibilities: string;
  requires_verification: boolean;
}

export interface JobTitleGroup {
  name: string;
  titles: JobTitle[];
}

export interface JobTitleCatalog {
  groups: JobTitleGroup[];
  titles: JobTitle[];
  minimum_role: Role;
  notice: string;
}

export interface RoleDecision {
  decision: "approve" | "reject";
  role?: Role;
  vendor_id?: string | null;
  note?: string | null;
}

export interface AuthSession {
  access_token: string;
  token_type: string;
  expires_at: number;
  user: User;
  permissions: string[];
}

export interface RegisterPayload {
  name: string;
  email: string;
  password: string;
  organization_code: string;
  job_title_id?: string | null;
  custom_job_title?: string | null;
}

export interface ProfileUpdate {
  name?: string;
  job_title_id?: string | null;
  custom_job_title?: string | null;
  phone?: string | null;
  timezone?: string | null;
}

export interface UserSession {
  id: string;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  ip: string | null;
  user_agent: string | null;
  last_seen_at: string | null;
}

export interface ActivityEntry {
  id: number;
  ts: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: string;
  detail: string;
}

export interface InvestigationSummary {
  id: string;
  incident_key: string;
  title: string;
  status: WorkflowStatus;
  severity: Severity;
  incident_type: string;
  business_impact: string | null;
  affected_services: string[];
  resolution_status: string;
  lifecycle_status: LifecycleStatus;
  priority: string;
  request_type: string;
  org_id: string | null;
  assigned_to: string | null;
  assigned_to_name: string | null;
  assigned_vendor_id: string | null;
  assigned_vendor_name: string | null;
  mode: string;
  replans: number;
  steps: number;
  llm_calls: number;
  tokens_used: number;
  latency_ms: number | null;
  created_at: string;
  completed_at: string | null;
  created_by_name: string | null;
}

export interface Claim {
  id: string;
  text: string;
  claim_type: "fact" | "inference" | "recommendation";
  evidence_ids: string[];
}

export interface ClaimVerification {
  claim_id: string;
  text: string;
  claim_type: string;
  status: "supported" | "unsupported" | "contradicted" | "insufficient_evidence";
  evidence_ids: string[];
  missing_evidence_ids?: string[];
  reason: string;
  overlap_score: number;
}

export interface Verification {
  claims?: ClaimVerification[];
  total?: number;
  supported?: number;
  unsupported?: number;
  contradicted?: number;
  insufficient?: number;
  groundedness_rate?: number | null;
  citation_validity_rate?: number | null;
  revision_notes?: string[];
  method?: string;
  has_blocking_issue?: boolean;
  rounds?: number;
}

export interface Hypothesis {
  id: string;
  statement: string;
  category: string;
  supporting_evidence_ids: string[];
  contradicting_evidence_ids?: string[];
  verified_facts: string[];
  assumptions: string[];
  next_check?: string | null;
}

export interface PlanTask {
  id: string;
  title: string;
  description: string;
  agent: string;
  depends_on?: string[];
  tools?: string[];
  knowledge_query?: string | null;
  success_criteria?: string;
  status?: string;
}

export interface Investigation extends InvestigationSummary {
  request: string;
  business_context: string | null;
  business_objective: string | null;
  interpretation: Record<string, any>;
  plan: PlanTask[];
  hypotheses: Hypothesis[];
  resolution: Record<string, any>;
  claims: Claim[];
  verification: Verification;
  report: IncidentReport;
  evaluation: Record<string, any>;
  error: { message: string; stage?: string } | null;
  provided_services: string[];
  pending_approval_id: string | null;
}

export interface IncidentReport {
  incident_id?: string;
  investigation_id?: string;
  generated_at?: string;
  original_request?: string;
  executive_summary?: string;
  business_objective?: string;
  business_impact?: string;
  severity?: string;
  affected_services?: string[];
  technical_summary?: string;
  root_cause_statement?: string;
  root_cause_confirmed?: boolean;
  hypotheses?: Hypothesis[];
  investigation_plan?: PlanTask[];
  retrieved_knowledge?: any[];
  tool_evidence?: any[];
  recommended_remediation?: {
    summary?: string;
    immediate_mitigation?: RemediationStep[];
    permanent_fix?: RemediationStep[];
    risk_notes?: string[];
    rollback_plan?: string;
    expected_outcome?: string;
  };
  claims?: Claim[];
  verification?: Verification;
  approval?: Record<string, any>;
  executed_actions?: any[];
  execution_verification?: { verified?: boolean; detail?: string; method?: string };
  resolution_status?: string;
  resolution_status_statement?: string;
  remaining_risks?: string[];
  recommended_next_steps?: string[];
  confidence_statement?: string;
  citations?: Citation[];
  mode?: string;
  metrics?: Record<string, any>;
  [key: string]: any;
}

export interface RemediationStep {
  order: number;
  title: string;
  description: string;
  owner: string;
  risk: string;
  verification: string;
}

export interface Citation {
  evidence_id: string;
  label: string;
  kind: "knowledge" | "tool" | string;
  title?: string;
  score?: number;
  is_demo?: boolean;
}

export interface WorkflowEvent {
  id: number;
  seq: number;
  ts: string;
  type: string;
  agent: string | null;
  title: string;
  detail: string | null;
  level: "info" | "warning" | "error";
  data: Record<string, any>;
}

export interface ToolInvocation {
  id: string;
  investigation_id: string | null;
  phase: string;
  tool_name: string;
  args: Record<string, any>;
  output: Record<string, any>;
  status: string;
  risk: string;
  permission: string;
  is_demo: boolean;
  attempts: number;
  latency_ms: number | null;
  error: string | null;
  created_at: string;
}

export interface Approval {
  id: string;
  investigation_id: string;
  incident_key: string | null;
  request_id: string | null;
  request_title: string | null;
  request_status: string | null;
  request_priority: string | null;
  request_submitted_at: string | null;
  requester_id: string | null;
  requester_name: string | null;
  requester_email: string | null;
  requester_job_title: string | null;
  requester_org: string | null;
  assigned_responder_name: string | null;
  proposed_action: string | null;
  approval_requested_at: string | null;
  notifications_sent: number;
  action_key: string;
  action_type: string;
  tool_name: string;
  target: string;
  reason: string;
  evidence: Citation[];
  risk: "low" | "medium" | "high" | "critical";
  expected_outcome: string;
  side_effects: string;
  rollback: string;
  params: Record<string, any>;
  params_hash: string;
  status: string;
  requested_at: string;
  decided_at: string | null;
  decided_by_name: string | null;
  decision_note: string | null;
  modification_request: string | null;
  can_decide: boolean;
  decision_blocked_reason?: string | null;
}

export interface Execution {
  id: string;
  investigation_id: string;
  approval_id: string;
  tool_name: string;
  params: Record<string, any>;
  status: string;
  response: Record<string, any>;
  verification: { verified?: boolean; detail?: string; method?: string };
  is_demo: boolean;
  latency_ms: number | null;
  error: string | null;
  created_at: string;
}

export interface TimelineResponse {
  investigation: Investigation;
  events: WorkflowEvent[];
  tool_invocations: ToolInvocation[];
  approval: Approval | null;
  execution: Execution | null;
  transitions: StatusTransition[];
  messages: InvestigationMessage[];
}

export interface StatusTransition {
  id: number;
  from_status: string | null;
  to_status: string;
  note: string | null;
  actor_name: string | null;
  actor_role: string | null;
  created_at: string;
}

export interface InvestigationMessage {
  id: string;
  investigation_id: string;
  author_name: string;
  author_role: string;
  body: string;
  created_at: string;
}

export interface Notification {
  id: string;
  type: string;
  title: string;
  body: string;
  link: string | null;
  approval_id: string | null;
  request_id: string | null;
  request_title: string | null;
  decision: string | null;
  actor_name: string | null;
  decision_note: string | null;
  request_status: string | null;
  read_at: string | null;
  created_at: string;
}

export interface Vendor {
  id: string;
  name: string;
  service_category: string;
  contact_email: string | null;
  status: string;
  is_demo: boolean;
}

export interface BillingSummary {
  organization: Organization;
  plan_code: string;
  plan_name: string;
  status: string;
  included_seats: number;
  included_requests: number;
  seats_used: number;
  requests_used: number;
  payment_processing: boolean;
  notice: string;
  invoices: Array<{
    id: string;
    number: string;
    period_start: string;
    period_end: string;
    amount_cents: number;
    currency: string;
    status: string;
    is_demo: boolean;
  }>;
}

export interface AdminUserCreate {
  name: string;
  email: string;
  password: string;
  role: Role;
  job_title_id?: string | null;
  custom_job_title?: string | null;
  vendor_id?: string | null;
}

export interface AdminUserUpdate {
  name?: string;
  role?: Role;
  job_title_id?: string | null;
  custom_job_title?: string | null;
  is_active?: boolean;
  vendor_id?: string | null;
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  category: string;
  filename: string;
  mime: string;
  size_bytes: number;
  status: string;
  chunk_count: number;
  is_seed: boolean;
  is_fictional: boolean;
  error: string | null;
  created_at: string;
}

export interface DocumentPreview extends KnowledgeDocument {
  text_preview: string;
  chunks: { chunk_index: number; id: string; text: string; tokens: number }[];
}

export interface KnowledgeHit {
  chunk_id: string;
  document_id: string;
  document_title: string;
  category: string;
  chunk_index: number;
  text: string;
  score: number;
  is_fictional: boolean;
  citation: string;
}

export interface KnowledgeSearchResponse {
  query: string;
  hits: KnowledgeHit[];
  took_ms: number;
  backend: string;
}

export interface EvaluationCase {
  id: string;
  scenario: string;
  category: string;
  expected: Record<string, any>;
  actual: Record<string, any>;
  passed: boolean;
  checks: { name: string; passed: boolean; detail: string }[];
  metrics: Record<string, any>;
  latency_ms: number | null;
  error: string | null;
}

export interface EvaluationRun {
  id: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  mode: string;
  dataset_version: string;
  summary: Record<string, any>;
  error: string | null;
  results?: EvaluationCase[];
}

export interface AuditEntry {
  id: number;
  ts: string;
  actor: string;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: string;
  detail: string;
  ip: string | null;
  meta: Record<string, any>;
}

export interface Integration {
  name: string;
  label: string;
  status: string;
  configured: boolean;
  detail: string;
  checked_at: string | null;
  latency_ms: number | null;
  capabilities: string[];
}

export interface SettingsView {
  environment: string;
  llm_model: string;
  llm_configured: boolean;
  llm_fallback_model: string;
  embedding_model: string;
  max_workflow_steps: number;
  max_replans: number;
  llm_max_calls_per_investigation: number;
  llm_token_budget_per_investigation: number;
  tool_timeout_seconds: number;
  retrieval_top_k: number;
  allowlisted_hosts: string[];
  github_repo: string | null;
  github_configured: boolean;
  live_network_enabled: boolean;
  demo_users_enabled: boolean;
  roles: string[];
  role_permissions: Record<string, string[]>;
  risk_matrix: Record<string, string[]>;
  version: string;
}

export interface OverviewStats {
  total: number;
  by_status: Record<string, number>;
  by_severity: Record<string, number>;
  by_lifecycle: Record<string, number>;
  by_priority: Record<string, number>;
  unassigned: number;
  assigned_to_me: number;
  awaiting_customer: number;
  verified_resolutions: number;
  verified_resolution_rate: number | null;
  mean_latency_ms: number | null;
  active_workflows: number;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface AssistantSuggestion {
  title: string;
  prompt: string;
  href?: string | null;
}

export interface AssistantExample {
  title: string;
  request: string;
  services: string[];
  context?: string | null;
}

export interface AssistantContext {
  open_requests: number;
  pending_approvals: number;
  unread_notifications: number;
  knowledge_documents: number;
}

export interface AssistantOverview {
  greeting: string;
  role: Role;
  org_name?: string | null;
  mode: "live" | "deterministic";
  notice: string;
  suggestions: AssistantSuggestion[];
  examples: AssistantExample[];
  context: AssistantContext;
}

export interface AssistantLink {
  label: string;
  href: string;
}

export interface AssistantReply {
  reply: string;
  mode: "live" | "deterministic";
  suggestions: AssistantSuggestion[];
  links: AssistantLink[];
}
