import { useState, type ReactNode } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  BrainCircuit,
  CheckCircle2,
  ChevronDown,
  CircleDashed,
  Clock,
  FileCheck2,
  FileText,
  GitBranch,
  Info,
  ListChecks,
  MinusCircle,
  PlayCircle,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  UserCheck,
  XCircle,
  Zap,
} from "lucide-react";
import { Badge, Card, ProgressBar } from "./ui/primitives";
import { cn, duration, formatTime, percent, titleCase } from "../lib/format";
import type { ClaimVerification, Severity, WorkflowEvent, WorkflowStatus } from "../lib/types";

/* -------------------------------------------------------------------------- */
/* Status & severity                                                          */
/* -------------------------------------------------------------------------- */
const STATUS_MAP: Record<string, { label: string; tone: "neutral" | "sky" | "success" | "warning" | "critical" | "steel" | "dark"; pulse?: boolean }> = {
  created: { label: "Created", tone: "neutral" },
  submitted: { label: "Submitted", tone: "neutral" },
  triaged: { label: "Triaged", tone: "sky" },
  in_progress: { label: "In progress", tone: "steel", pulse: true },
  awaiting_customer: { label: "Awaiting customer", tone: "warning" },
  resolved: { label: "Resolved", tone: "success" },
  closed: { label: "Closed", tone: "neutral" },
  escalated: { label: "Escalated", tone: "critical" },
  interpreting: { label: "Interpreting", tone: "steel", pulse: true },
  planning: { label: "Planning", tone: "steel", pulse: true },
  investigating: { label: "Investigating", tone: "steel", pulse: true },
  analyzing: { label: "Analyzing", tone: "steel", pulse: true },
  resolving: { label: "Resolving", tone: "steel", pulse: true },
  verifying: { label: "Verifying", tone: "steel", pulse: true },
  executing: { label: "Executing", tone: "steel", pulse: true },
  reporting: { label: "Reporting", tone: "steel", pulse: true },
  awaiting_approval: { label: "Awaiting approval", tone: "warning" },
  awaiting_clarification: { label: "Clarification needed", tone: "warning" },
  needs_clarification: { label: "Clarification needed", tone: "warning" },
  approved: { label: "Approved", tone: "sky" },
  rejected: { label: "Rejected", tone: "critical" },
  completed: { label: "Completed", tone: "success" },
  partially_completed: { label: "Partial", tone: "warning" },
  failed: { label: "Failed", tone: "critical" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export function StatusBadge({ status }: { status: WorkflowStatus | string }) {
  const meta = STATUS_MAP[status] ?? { label: titleCase(status), tone: "neutral" as const };
  return (
    <Badge tone={meta.tone} dot className={cn(meta.pulse && "animate-pulse-soft")}>
      {meta.label}
    </Badge>
  );
}

export function LifecycleBadge({ status }: { status: string }) {
  const meta = STATUS_MAP[status] ?? { label: titleCase(status), tone: "neutral" as const };
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

const ROLE_LABEL: Record<string, string> = {
  customer: "Business user",
  admin: "Administrator",
  responder: "IT responder",
  approver: "Approver",
  vendor: "Vendor",
};

export function RoleBadge({ role }: { role: string }) {
  const tone =
    role === "admin" ? "dark" : role === "approver" ? "warning" : role === "responder" ? "steel" : role === "vendor" ? "sky" : "neutral";
  return <Badge tone={tone}>{ROLE_LABEL[role] ?? titleCase(role)}</Badge>;
}

export function roleLabel(role?: string | null): string {
  return ROLE_LABEL[role ?? ""] ?? titleCase(role ?? "user");
}

export function SeverityBadge({ severity, size = "sm" }: { severity: Severity | string; size?: "sm" | "lg" }) {
  const tone =
    severity === "critical" ? "critical" : severity === "high" ? "warning" : severity === "medium" ? "sky" : "neutral";
  return (
    <Badge tone={tone} className={size === "lg" ? "px-2.5 py-1 text-xs" : undefined}>
      {severity === "unknown" ? "Unclassified" : severity}
    </Badge>
  );
}

export function ResolutionBadge({ status }: { status: string }) {
  const map: Record<string, { label: string; tone: "success" | "warning" | "critical" | "neutral" | "sky" }> = {
    resolved_verified: { label: "Verified resolved", tone: "success" },
    action_executed_unverified: { label: "Executed · unverified", tone: "warning" },
    demo_execution_unverified: { label: "Demo execution · unverified", tone: "warning" },
    awaiting_action: { label: "Awaiting action", tone: "sky" },
    unresolved: { label: "Unresolved", tone: "critical" },
    verification_pending: { label: "Verification pending", tone: "sky" },
    cancelled: { label: "Cancelled", tone: "neutral" },
  };
  const meta = map[status] ?? { label: titleCase(status), tone: "neutral" as const };
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

/* -------------------------------------------------------------------------- */
/* Metric card                                                                */
/* -------------------------------------------------------------------------- */
export function MetricCard({
  label,
  value,
  hint,
  icon,
  tone = "steel",
  footer,
  loading,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: ReactNode;
  tone?: "steel" | "success" | "warning" | "critical" | "neutral";
  footer?: ReactNode;
  loading?: boolean;
}) {
  const iconTone = {
    steel: "bg-[#eaf2f9] text-steel-dark",
    success: "bg-green-50 text-success",
    warning: "bg-amber-50 text-warning",
    critical: "bg-red-50 text-critical",
    neutral: "bg-slate-100 text-slate-500",
  }[tone];
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-3">
        <p className="label">{label}</p>
        {icon ? <span className={cn("flex h-8 w-8 items-center justify-center rounded-lg", iconTone)}>{icon}</span> : null}
      </div>
      <div className="mt-2">
        {loading ? <div className="h-8 w-20 animate-pulse-soft rounded bg-slate-200" /> : (
          <p className="text-[26px] font-semibold leading-none tracking-tight text-storm-deep">{value}</p>
        )}
      </div>
      {hint ? <p className="mt-2 text-[12px] leading-snug text-slate-500">{hint}</p> : null}
      {footer ? <div className="mt-3">{footer}</div> : null}
    </Card>
  );
}

/* -------------------------------------------------------------------------- */
/* Timeline                                                                   */
/* -------------------------------------------------------------------------- */
const EVENT_ICON: Record<string, ReactNode> = {
  workflow_start: <PlayCircle className="h-3.5 w-3.5" />,
  workflow_end: <CheckCircle2 className="h-3.5 w-3.5" />,
  workflow_completed: <CheckCircle2 className="h-3.5 w-3.5" />,
  node_start: <CircleDashed className="h-3.5 w-3.5" />,
  node_end: <CheckCircle2 className="h-3.5 w-3.5" />,
  decision: <BrainCircuit className="h-3.5 w-3.5" />,
  plan_created: <ListChecks className="h-3.5 w-3.5" />,
  retrieval: <Search className="h-3.5 w-3.5" />,
  evidence: <BookOpen className="h-3.5 w-3.5" />,
  tool_plan: <Stethoscope className="h-3.5 w-3.5" />,
  tool_call: <Zap className="h-3.5 w-3.5" />,
  tool_result: <CheckCircle2 className="h-3.5 w-3.5" />,
  tool_error: <AlertTriangle className="h-3.5 w-3.5" />,
  hypothesis: <Sparkles className="h-3.5 w-3.5" />,
  resolution: <FileText className="h-3.5 w-3.5" />,
  claims_extracted: <FileCheck2 className="h-3.5 w-3.5" />,
  verification: <ShieldCheck className="h-3.5 w-3.5" />,
  verification_warning: <ShieldAlert className="h-3.5 w-3.5" />,
  revision: <RefreshCw className="h-3.5 w-3.5" />,
  approval_requested: <UserCheck className="h-3.5 w-3.5" />,
  approval_received: <UserCheck className="h-3.5 w-3.5" />,
  approval_changes_requested: <RefreshCw className="h-3.5 w-3.5" />,
  execution_start: <Zap className="h-3.5 w-3.5" />,
  execution_result: <ShieldCheck className="h-3.5 w-3.5" />,
  execution_blocked: <ShieldAlert className="h-3.5 w-3.5" />,
  execution_deduplicated: <ShieldCheck className="h-3.5 w-3.5" />,
  replan: <GitBranch className="h-3.5 w-3.5" />,
  recovery: <RefreshCw className="h-3.5 w-3.5" />,
  cancelled: <MinusCircle className="h-3.5 w-3.5" />,
  rejected: <XCircle className="h-3.5 w-3.5" />,
  report_ready: <FileCheck2 className="h-3.5 w-3.5" />,
  clarification_required: <Info className="h-3.5 w-3.5" />,
  uncertainty: <AlertTriangle className="h-3.5 w-3.5" />,
  degraded: <AlertTriangle className="h-3.5 w-3.5" />,
  knowledge_gap: <AlertTriangle className="h-3.5 w-3.5" />,
  security: <ShieldAlert className="h-3.5 w-3.5" />,
  status: <Info className="h-3.5 w-3.5" />,
};

export function TimelineEvent({ event, isLast }: { event: WorkflowEvent; isLast: boolean }) {
  const [open, setOpen] = useState(false);
  const levelTone =
    event.level === "error"
      ? "border-critical/30 bg-red-50 text-critical"
      : event.level === "warning"
        ? "border-amber-200 bg-amber-50 text-warning"
        : "border-border bg-white text-steel-dark";
  const hasData = event.data && Object.keys(event.data).length > 0;

  return (
    <motion.li
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className="relative pl-8"
    >
      <span className={cn("absolute left-0 top-0.5 flex h-6 w-6 items-center justify-center rounded-full border", levelTone)}>
        {EVENT_ICON[event.type] ?? <Info className="h-3.5 w-3.5" />}
      </span>
      {!isLast ? <span className="absolute left-3 top-7 h-[calc(100%-1.25rem)] w-px bg-border" /> : null}
      <div className="pb-5">
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
          <p className="text-[13px] font-medium leading-snug text-storm-deep">{event.title}</p>
          <span className="mono shrink-0 text-slate-400">{formatTime(event.ts)}</span>
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          {event.agent ? <span className="text-[11px] font-medium text-steel-dark">{event.agent}</span> : null}
          {event.data?.duration_ms ? (
            <span className="mono rounded bg-ice px-1.5 py-0.5 text-[10px] text-slate-500">
              {duration(event.data.duration_ms)}
            </span>
          ) : null}
          {event.data?.is_demo ? <Badge tone="warning">demo data</Badge> : null}
          {event.data?.is_demo === false && event.type === "tool_result" ? <Badge tone="success">live API</Badge> : null}
        </div>
        {event.detail ? (
          <p className="mt-1 whitespace-pre-wrap break-words text-[12.5px] leading-relaxed text-slate-600">{event.detail}</p>
        ) : null}
        {hasData ? (
          <div className="mt-1.5">
            <button
              onClick={() => setOpen((v) => !v)}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-steel-dark hover:text-storm"
            >
              <ChevronDown className={cn("h-3 w-3 transition-transform", open && "rotate-180")} />
              {open ? "Hide" : "Show"} structured detail
            </button>
            {open ? (
              <pre className="mono mt-1.5 max-h-64 overflow-auto rounded-lg border border-border bg-ice p-3 text-[10.5px] leading-relaxed text-storm">
                {JSON.stringify(event.data, null, 2)}
              </pre>
            ) : null}
          </div>
        ) : null}
      </div>
    </motion.li>
  );
}

/* -------------------------------------------------------------------------- */
/* Claims                                                                     */
/* -------------------------------------------------------------------------- */
export function ClaimRow({ claim }: { claim: ClaimVerification }) {
  const meta = {
    supported: { tone: "success" as const, icon: <CheckCircle2 className="h-3.5 w-3.5" />, label: "Supported" },
    unsupported: { tone: "critical" as const, icon: <XCircle className="h-3.5 w-3.5" />, label: "Unsupported" },
    contradicted: { tone: "warning" as const, icon: <AlertTriangle className="h-3.5 w-3.5" />, label: "Contradicted" },
    insufficient_evidence: { tone: "neutral" as const, icon: <Info className="h-3.5 w-3.5" />, label: "Insufficient" },
  }[claim.status] ?? { tone: "neutral" as const, icon: <Info className="h-3.5 w-3.5" />, label: claim.status };

  return (
    <div className="border-b border-border py-2.5 last:border-0">
      <div className="flex items-start justify-between gap-2">
        <p className="text-[12.5px] leading-relaxed text-storm">{claim.text}</p>
        <Badge tone={meta.tone} className="shrink-0">
          {meta.icon}
          {meta.label}
        </Badge>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
        <span className="rounded bg-ice px-1.5 py-0.5 font-medium">{claim.claim_type}</span>
        <span>{Math.round(claim.overlap_score * 100)}% evidence overlap</span>
        {claim.evidence_ids.length > 0 ? <span>{claim.evidence_ids.length} citation(s)</span> : <span>no citation</span>}
      </div>
      <p className="mt-1 text-[11.5px] leading-relaxed text-slate-500">{claim.reason}</p>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Evidence                                                                   */
/* -------------------------------------------------------------------------- */
export function EvidenceCard({
  label,
  kind,
  score,
  isDemo,
  meta,
  body,
}: {
  label: string;
  kind: string;
  score?: number;
  isDemo?: boolean;
  meta?: string;
  body?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-xl border border-border bg-white p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-[12.5px] font-medium text-storm-deep" title={label}>
            {label}
          </p>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge tone={kind === "knowledge" ? "sky" : "steel"}>{kind === "knowledge" ? "enterprise doc" : "tool output"}</Badge>
            {isDemo ? <Badge tone="warning">fictional demo</Badge> : null}
            {score !== undefined ? (
              <span className="mono text-[10px] text-slate-500">relevance {(score * 100).toFixed(0)}%</span>
            ) : null}
          </div>
        </div>
        {body ? (
          <button
            onClick={() => setOpen((v) => !v)}
            className="rounded p-1 text-slate-400 hover:bg-ice hover:text-storm"
            aria-label={open ? "Collapse evidence" : "Expand evidence"}
          >
            <ChevronDown className={cn("h-4 w-4 transition-transform", open && "rotate-180")} />
          </button>
        ) : null}
      </div>
      {meta ? <p className="mt-1.5 text-[11px] text-slate-500">{meta}</p> : null}
      {open && body ? (
        <p className="mt-2 whitespace-pre-wrap break-words rounded-lg bg-ice p-2.5 text-[11.5px] leading-relaxed text-slate-700">
          {body}
        </p>
      ) : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Verification summary                                                       */
/* -------------------------------------------------------------------------- */
export function VerificationSummary({
  verification,
}: {
  verification: { total?: number; supported?: number; unsupported?: number; contradicted?: number; insufficient?: number; groundedness_rate?: number | null; citation_validity_rate?: number | null };
}) {
  const rate = verification.groundedness_rate;
  return (
    <div className="space-y-3">
      <div className="flex items-end justify-between">
        <div>
          <p className="label">Claim groundedness</p>
          <p className="mt-1 text-2xl font-semibold text-storm-deep">{percent(rate, 0)}</p>
        </div>
        <div className="text-right">
          <p className="label">Citations valid</p>
          <p className="mt-1 text-2xl font-semibold text-storm-deep">{percent(verification.citation_validity_rate, 0)}</p>
        </div>
      </div>
      <ProgressBar
        value={rate ?? 0}
        tone={rate === null || rate === undefined ? "steel" : rate >= 0.7 ? "success" : rate >= 0.4 ? "warning" : "critical"}
      />
      <div className="grid grid-cols-4 gap-1.5 text-center">
        {[
          ["Supported", verification.supported ?? 0, "text-success"],
          ["Unsupported", verification.unsupported ?? 0, "text-critical"],
          ["Contradicted", verification.contradicted ?? 0, "text-warning"],
          ["Insufficient", verification.insufficient ?? 0, "text-slate-500"],
        ].map(([label, value, color]) => (
          <div key={String(label)} className="rounded-lg bg-ice px-1.5 py-2">
            <p className={cn("text-sm font-semibold", String(color))}>{String(value)}</p>
            <p className="text-[10px] font-medium text-slate-500">{label}</p>
          </div>
        ))}
      </div>
      <p className="text-[10.5px] leading-relaxed text-slate-400">
        Deterministic verification (citation existence, content coverage, status-code conflicts). Not a guarantee that
        all hallucination is eliminated.
      </p>
    </div>
  );
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-2 flex items-center justify-between">
      <h4 className="text-[11px] font-semibold uppercase tracking-[0.09em] text-slate-500">{children}</h4>
      {action}
    </div>
  );
}

export function KeyValue({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-border py-2 last:border-0">
      <span className="text-[11.5px] font-medium text-slate-500">{label}</span>
      <span className="max-w-[62%] break-words text-right text-[12.5px] text-storm">{children}</span>
    </div>
  );
}

export function ArrowLink({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1 text-[12px] font-medium text-steel-dark">
      {children}
      <ArrowRight className="h-3 w-3" />
    </span>
  );
}

export function ClockLabel({ ms }: { ms?: number | null }) {
  return (
    <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
      <Clock className="h-3 w-3" />
      {duration(ms)}
    </span>
  );
}
