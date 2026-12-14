import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  ChevronRight,
  CircleDashed,
  ClipboardCheck,
  Clock3,
  Download,
  FileDown,
  FileText,
  GitBranch,
  Info,
  ListChecks,
  Loader2,
  MessageSquare,
  MessageSquareWarning,
  PlayCircle,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Stethoscope,
  Terminal,
  Timer,
  UserCheck,
  Users,
  Wifi,
  WifiOff,
  XCircle,
  Zap,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  Dialog,
  EmptyState,
  ErrorNotice,
  Label,
  ProgressBar,
  Select,
  Skeleton,
  Spinner,
  Textarea,
} from "../components/ui/primitives";
import {
  ClaimRow,
  EvidenceCard,
  KeyValue,
  LifecycleBadge,
  ResolutionBadge,
  SectionTitle,
  SeverityBadge,
  StatusBadge,
  TimelineEvent,
  VerificationSummary,
} from "../components/domain";
import { useAuth } from "../lib/auth";
import { api, apiBase, ApiError, getToken } from "../lib/api";
import { compactNumber, cn, duration, formatDate, formatTime, percent, titleCase } from "../lib/format";
import { useWorkflowStream } from "../lib/stream";
import type {
  Approval,
  ClaimVerification,
  Execution,
  Hypothesis,
  Investigation,
  PlanTask,
  TimelineResponse,
  ToolInvocation,
  WorkflowEvent,
} from "../lib/types";

const TERMINAL = new Set([
  "completed",
  "partially_completed",
  "failed",
  "cancelled",
  "rejected",
  "needs_clarification",
  "awaiting_clarification",
]);

const REFETCH_EVENTS = new Set([
  "approval_requested",
  "approval_received",
  "approval_changes_requested",
  "execution_result",
  "execution_blocked",
  "workflow_end",
  "workflow_completed",
  "report_ready",
  "verification",
  "verification_warning",
  "rejected",
  "clarification_required",
  "cancelled",
  "recovery",
  "degraded",
]);

const PHASES = [
  { key: "interpreting", label: "Interpret" },
  { key: "planning", label: "Plan" },
  { key: "investigating", label: "Investigate" },
  { key: "analyzing", label: "Analyze" },
  { key: "resolving", label: "Resolve" },
  { key: "verifying", label: "Verify" },
  { key: "reporting", label: "Report" },
];

type Tab = "timeline" | "evidence" | "report" | "conversation";

export function InvestigationWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { has, user } = useAuth();

  const [timeline, setTimeline] = useState<TimelineResponse | null>(null);
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("timeline");
  const [decisionOpen, setDecisionOpen] = useState<null | "approve" | "reject" | "request_changes">(null);
  const [decisionNote, setDecisionNote] = useState("");
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [clarification, setClarification] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [claimsOpen, setClaimsOpen] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const [messageBody, setMessageBody] = useState("");
  const [sendingMessage, setSendingMessage] = useState(false);
  const [assignees, setAssignees] = useState<Array<{ id: string; name: string; role: string }>>([]);
  const [assignValue, setAssignValue] = useState("");
  const [priorityValue, setPriorityValue] = useState("medium");
  const [savingAssignment, setSavingAssignment] = useState(false);
  const feedRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const clarificationCardRef = useRef<HTMLDivElement>(null);

  const load = useCallback(
    async (silent = false) => {
      if (!id) return;
      if (!silent) setLoading(true);
      try {
        const data = await api<TimelineResponse>(`/investigations/${id}/timeline`);
        setTimeline(data);
        setEvents((prev) => {
          const byId = new Map<number, WorkflowEvent>();
          for (const event of data.events) byId.set(event.id, event);
          // Keep any newer event that arrived over SSE while the request was in flight.
          for (const event of prev) if (!byId.has(event.id)) byId.set(event.id, event);
          return [...byId.values()].sort((a, b) => a.id - b.id);
        });
        setError(null);
      } catch (err) {
        if (!silent) setError(err instanceof ApiError ? err.message : "Unable to load the investigation");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [id],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const investigation = timeline?.investigation ?? null;
  const status = investigation?.status ?? "created";
  const terminal = TERMINAL.has(status);
  const streamEnabled = Boolean(id) && !terminal;
  const awaitingClarification =
    status === "awaiting_clarification" || status === "needs_clarification";
  const awaitingApproval = status === "awaiting_approval";

  // Poll the persisted timeline at a slow cadence as a resilience backstop; all
  // progressive updates still come from the real backend event log.
  useEffect(() => {
    if (!id || terminal) return;
    const timer = window.setInterval(() => void load(true), 6000);
    return () => window.clearInterval(timer);
  }, [id, terminal, load]);

  const stream = useWorkflowStream({
    investigationId: id ?? null,
    enabled: streamEnabled,
    since: 0,
    onEvent: (event) => {
      setEvents((prev) => (prev.some((e) => e.id === event.id) ? prev : [...prev, event]));
      if (REFETCH_EVENTS.has(event.type)) void load(true);
    },
    onDone: () => void load(true),
    onError: () => {
      /* stream retries internally; polling keeps the view accurate */
    },
  });

  useEffect(() => {
    if (!autoScroll) return;
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [events.length, autoScroll]);

  const approval: Approval | null = timeline?.approval ?? null;
  const orgName = user?.org_name ?? "your organisation";
  const blockedCopy = approval
    ? approvalBlockedCopy(approval, orgName)
    : `Waiting for an authorised administrator or approver in ${orgName} to approve the exact parameters.`;
  const execution: Execution | null = timeline?.execution ?? null;
  const verification = investigation?.verification ?? {};
  const report = investigation?.report ?? {};
  const hypotheses: Hypothesis[] = investigation?.hypotheses ?? [];
  const plan: PlanTask[] = investigation?.plan ?? [];

  // Assignment controls are only offered to roles the API allows to assign.
  useEffect(() => {
    if (!has("investigation:assign")) return;
    api<Array<{ id: string; name: string; role: string }>>("/admin/users?limit=200")
      .then((rows) => setAssignees(rows.filter((row) => row.role === "responder" || row.role === "admin")))
      .catch(() => setAssignees([]));
  }, [has]);

  useEffect(() => {
    if (!investigation) return;
    setAssignValue(investigation.assigned_to ?? "");
    setPriorityValue(investigation.priority ?? "medium");
  }, [investigation?.id]);

  // When a request is sent back for clarification, bring the answer box into
  // view and focus it once. The banner above also links back here.
  useEffect(() => {
    if (!awaitingClarification) return;
    const timer = window.setTimeout(() => {
      clarificationCardRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
      const input = document.getElementById("clarification-input");
      if (input instanceof HTMLTextAreaElement) input.focus({ preventScroll: true });
    }, 450);
    return () => window.clearTimeout(timer);
  }, [awaitingClarification, investigation?.id]);

  const phaseIndex = useMemo(() => {
    if (status === "completed" || status === "partially_completed" || status === "rejected") return PHASES.length;
    const index = PHASES.findIndex((p) => p.key === status);
    if (index >= 0) return index;
    if (status === "awaiting_approval" || status === "executing" || status === "approved") return 5;
    return 0;
  }, [status]);

  const decide = async (decision: "approve" | "reject" | "request_changes") => {
    if (!approval || !id) return;
    setDecisionBusy(true);
    setDecisionError(null);
    try {
      await api<Approval>(`/approvals/${approval.id}/decision`, {
        method: "POST",
        body: {
          decision,
          note: decisionNote.trim() || null,
          modification_request: decision === "request_changes" ? decisionNote.trim() : null,
          expected_params_hash: approval.params_hash,
        },
      });
      setDecisionOpen(null);
      setDecisionNote("");
      await load(true);
    } catch (err) {
      setDecisionError(err instanceof ApiError ? err.message : "The decision could not be recorded.");
    } finally {
      setDecisionBusy(false);
    }
  };

  const submitClarification = async () => {
    if (!id || clarification.trim().length < 8) return;
    setBusy("clarify");
    setActionError(null);
    try {
      await api(`/investigations/${id}/clarify`, { method: "POST", body: { clarification: clarification.trim() } });
      setClarification("");
      await load(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Clarification could not be submitted.");
    } finally {
      setBusy(null);
    }
  };

  const cancel = async () => {
    if (!id) return;
    if (!window.confirm("Cancel this investigation? No further tools will execute.")) return;
    setBusy("cancel");
    setActionError(null);
    try {
      await api(`/investigations/${id}/cancel`, { method: "POST" });
      await load(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Cancellation failed.");
    } finally {
      setBusy(null);
    }
  };

  const sendMessage = async () => {
    if (!id || messageBody.trim().length === 0) return;
    setSendingMessage(true);
    setActionError(null);
    try {
      await api(`/investigations/${id}/messages`, {
        method: "POST",
        body: { body: messageBody.trim() },
      });
      setMessageBody("");
      await load(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Your message could not be sent.");
    } finally {
      setSendingMessage(false);
    }
  };

  const saveAssignment = async () => {
    if (!id) return;
    setSavingAssignment(true);
    setActionError(null);
    try {
      await api(`/investigations/${id}/assign`, {
        method: "POST",
        body: { assigned_to: assignValue || null, priority: priorityValue },
      });
      await load(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "The assignment could not be saved.");
    } finally {
      setSavingAssignment(false);
    }
  };

  const download = async (format: "json" | "md") => {    if (!id || !investigation) return;
    try {
      const response = await fetch(`${apiBase}/investigations/${id}/report?format=${format}`, {
        headers: { Authorization: `Bearer ${getToken() ?? ""}` },
      });
      if (!response.ok) throw new Error(`Report unavailable (${response.status})`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${investigation.incident_key}-report.${format}`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Download failed");
    }
  };

  const revealClarification = () => {
    clarificationCardRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    window.setTimeout(() => document.getElementById("clarification-input")?.focus(), 250);
  };

  const revealApproval = () => {
    document.getElementById("approval-card")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  if (loading && !timeline) {
    return (
      <div className="mx-auto max-w-[1500px] space-y-4">
        <Skeleton className="h-9 w-72" />
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[290px_minmax(0,1fr)_360px]">
          <Skeleton className="h-[520px]" />
          <Skeleton className="h-[520px]" />
          <Skeleton className="h-[520px]" />
        </div>
      </div>
    );
  }

  if (error || !investigation) {
    return (
      <div className="mx-auto max-w-3xl py-10">
        <ErrorNotice title="Investigation unavailable" message={error ?? "Not found"} onRetry={() => void load()} />
        <Button variant="outline" className="mt-4" onClick={() => navigate("/incidents")}>
          <ArrowLeft className="h-4 w-4" /> Back to incidents
        </Button>
      </div>
    );
  }

  const deterministic = investigation.mode === "deterministic";

  return (
    <div className="mx-auto max-w-[1560px]">
      <div className="mb-3 flex items-center gap-2 text-[11.5px] text-slate-500">
        <Link to="/incidents" className="inline-flex items-center gap-1 hover:text-storm">
          <ArrowLeft className="h-3.5 w-3.5" /> Incidents
        </Link>
        <ChevronRight className="h-3 w-3" />
        <span className="mono text-slate-400">{investigation.incident_key}</span>
      </div>

      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <LifecycleBadge status={investigation.lifecycle_status} />
        <StatusBadge status={status} />
        <SeverityBadge severity={investigation.severity} />
        <Badge tone="neutral">{titleCase(investigation.request_type)}</Badge>
        <Badge tone={investigation.priority === "critical" || investigation.priority === "high" ? "critical" : "warning"}>
          {investigation.priority} priority
        </Badge>
        <span className="text-[11px] text-slate-500">
          Assigned to {investigation.assigned_to_name ?? investigation.assigned_vendor_name ?? "nobody yet"}
        </span>
      </div>

      <PageHeader
        eyebrow={`${titleCase(investigation.incident_type)} · ${investigation.mode} mode`}
        title={investigation.title}
        description={investigation.request}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => download("md")} disabled={!report?.executive_summary}>
              <FileDown className="h-4 w-4" /> Markdown
            </Button>
            <Button variant="outline" size="sm" onClick={() => download("json")} disabled={!report?.executive_summary}>
              <Download className="h-4 w-4" /> JSON
            </Button>
            {!terminal && has("investigation:cancel") ? (
              <Button variant="outline" size="sm" onClick={cancel} loading={busy === "cancel"}>
                <Square className="h-3.5 w-3.5" /> Cancel
              </Button>
            ) : null}
          </>
        }
      />

      {awaitingClarification ? (
        <div
          role="alert"
          aria-live="assertive"
          className="mb-3 flex flex-wrap items-start gap-3 rounded-2xl border-2 border-amber-300 bg-gradient-to-r from-amber-50 via-amber-50/70 to-white px-4 py-3 shadow-[0_0_0_4px_rgba(251,191,36,0.14)]"
        >
          <span className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-amber-400/20 text-amber-700">
            <MessageSquareWarning className="h-5 w-5" />
            <span className="absolute -right-0.5 -top-0.5 h-3 w-3 animate-ping rounded-full bg-amber-500" />
            <span className="absolute -right-0.5 -top-0.5 h-3 w-3 rounded-full bg-amber-500" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[13px] font-semibold text-amber-900">
              Clarification required — the workflow is paused
            </p>
            <p className="mt-0.5 text-[11.5px] leading-relaxed text-amber-800">
              {investigation.interpretation?.clarification_question ||
                "Add the specific service, symptom or business impact so the investigation can proceed safely."}{" "}
              Nothing is guessed and no tool runs until you answer.
            </p>
          </div>
          <Button
            size="sm"
            variant="outline"
            className="border-amber-300 bg-white text-amber-900 hover:bg-amber-100"
            onClick={revealClarification}
          >
            Answer now
          </Button>
        </div>
      ) : null}

      {awaitingApproval ? (
        <div
          role="alert"
          aria-live="assertive"
          className="mb-3 flex flex-wrap items-start gap-3 rounded-2xl border-2 border-amber-300 bg-gradient-to-r from-amber-50 via-amber-50/70 to-white px-4 py-3 shadow-[0_0_0_4px_rgba(251,191,36,0.14)]"
        >
          <span className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-amber-400/20 text-amber-700">
            <ShieldAlert className="h-5 w-5" />
            <span className="absolute -right-0.5 -top-0.5 h-3 w-3 animate-ping rounded-full bg-amber-500" />
            <span className="absolute -right-0.5 -top-0.5 h-3 w-3 rounded-full bg-amber-500" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[13px] font-semibold text-amber-900">
              Administrator approval required — nothing has executed yet
            </p>
            <p className="mt-0.5 text-[11.5px] leading-relaxed text-amber-800">
              {approval?.can_decide
                ? "You can decide this request. Review the exact parameters, evidence and rollback plan below."
                : blockedCopy}{" "}
              The workflow resumes automatically after a decision.
            </p>
          </div>
          <Button
            size="sm"
            variant="outline"
            className="border-amber-300 bg-white text-amber-900 hover:bg-amber-100"
            onClick={revealApproval}
          >
            {approval?.can_decide ? "Review decision" : "View approval"}
          </Button>
        </div>
      ) : null}

      {deterministic ? (
        <div className="mb-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11.5px] leading-relaxed text-amber-800">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <p>
            Deterministic mode: this investigation was produced by ResolveIQ's built-in rules engine instead of a live
            language model, so every result is reproducible and labelled as such.
          </p>
        </div>
      ) : null}
      {actionError ? <ErrorNotice message={actionError} className="mb-3" /> : null}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[290px_minmax(0,1fr)_370px]">
        {/* ---------------------------- LEFT: plan ---------------------------- */}
        <div className="space-y-4 xl:sticky xl:top-[72px] xl:max-h-[calc(100vh-88px)] xl:overflow-y-auto xl:pr-1">
          <Card className="p-4">
            <div className="flex items-center justify-between gap-2">
              <StatusBadge status={status} />
              <SeverityBadge severity={investigation.severity} size="lg" />
            </div>
            <div className="mt-3 space-y-0">
              <KeyValue label="Incident">{investigation.incident_key}</KeyValue>
              <KeyValue label="Opened">{formatDate(investigation.created_at)}</KeyValue>
              <KeyValue label="Owner">{investigation.created_by_name}</KeyValue>
              <KeyValue label="Lifecycle">{titleCase(investigation.lifecycle_status.replace(/_/g, " "))}</KeyValue>
              <KeyValue label="Assignee">{investigation.assigned_to_name ?? investigation.assigned_vendor_name ?? "Unassigned"}</KeyValue>
              <KeyValue label="Priority">{investigation.priority}</KeyValue>
              <KeyValue label="Steps">{investigation.steps}</KeyValue>
              <KeyValue label="Replans">{investigation.replans}</KeyValue>
              <KeyValue label="LLM calls">{investigation.llm_calls}</KeyValue>
              <KeyValue label="Tokens">{compactNumber(investigation.tokens_used)}</KeyValue>
              <KeyValue label="Duration">{duration(investigation.latency_ms)}</KeyValue>
            </div>
            {investigation.affected_services.length ? (
              <div className="mt-3 flex flex-wrap gap-1">
                {investigation.affected_services.map((service) => (
                  <Badge key={service} tone="sky">
                    {service}
                  </Badge>
                ))}
              </div>
            ) : null}
          </Card>

          <Card>
            <CardHeader title="Execution plan" subtitle="Generated per request" icon={<ListChecks className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-3">
              {plan.length === 0 ? (
                <p className="text-[11.5px] text-slate-500">The planning agent has not produced a plan yet.</p>
              ) : (
                plan.map((task, index) => {
                  const done =
                    phaseIndex >= 2 &&
                    (task.status === "completed" ||
                      ["completed", "partially_completed", "rejected"].includes(status) ||
                      phaseIndex > 2);
                  const active = !done && (status === "investigating" || status === "planning");
                  return (
                    <div key={task.id ?? index} className="flex gap-2.5">
                      <span className="mt-0.5 shrink-0">
                        {done ? (
                          <CheckCircle2 className="h-4 w-4 text-success" />
                        ) : active ? (
                          <Loader2 className="h-4 w-4 animate-spin text-steel-dark" />
                        ) : (
                          <CircleDashed className="h-4 w-4 text-slate-300" />
                        )}
                      </span>
                      <div className="min-w-0">
                        <p className="text-[12px] font-medium leading-snug text-storm">{task.title}</p>
                        <p className="mt-0.5 line-clamp-2 text-[11px] leading-relaxed text-slate-500">{task.description}</p>
                        <div className="mt-1 flex flex-wrap gap-1">
                          {task.agent ? <Badge tone="steel">{task.agent}</Badge> : null}
                          {(task.tools ?? []).slice(0, 2).map((tool) => (
                            <Badge key={tool} tone="neutral">
                              {tool}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Hypotheses" subtitle="Ranked, evidence-linked" icon={<Sparkles className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-3">
              {hypotheses.length === 0 ? (
                <p className="text-[11.5px] text-slate-500">No hypotheses generated yet.</p>
              ) : (
                hypotheses.map((hypothesis, index) => (
                  <div key={hypothesis.id ?? index} className="rounded-lg border border-border bg-white p-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-[12px] font-medium leading-snug text-storm">{hypothesis.statement}</p>
                      {index === 0 ? <Badge tone="dark">primary</Badge> : null}
                    </div>
                    <div className="mt-1 flex items-center gap-2 text-[10.5px] text-slate-500">
                      <span>{hypothesis.supporting_evidence_ids?.length ?? 0} supporting</span>
                      <span>·</span>
                      <span>{hypothesis.contradicting_evidence_ids?.length ?? 0} contradicting</span>
                    </div>
                  </div>
                ))
              )}
            </CardBody>
          </Card>
        </div>

        {/* --------------------------- CENTER: live --------------------------- */}
        <div className="min-w-0">
          <Card className="overflow-hidden">
            <div className="border-b border-border px-4 pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1 rounded-lg bg-ice p-0.5">
                  {(
                    [
                      ["timeline", "Timeline", <PlayCircle className="h-3.5 w-3.5" />],
                      ["evidence", "Evidence", <BookOpen className="h-3.5 w-3.5" />],
                      ["report", "Report", <FileText className="h-3.5 w-3.5" />],
                      ["conversation", "Conversation", <MessageSquare className="h-3.5 w-3.5" />],
                    ] as const
                  ).map(([key, label, icon]) => (
                    <button
                      key={key}
                      onClick={() => setTab(key)}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[12px] font-medium transition-colors",
                        tab === key ? "bg-white text-storm shadow-card" : "text-slate-500 hover:text-storm",
                      )}
                      aria-pressed={tab === key}
                    >
                      {icon}
                      {label}
                      {key === "evidence" && timeline?.tool_invocations.length ? (
                        <span className="mono rounded bg-sky-pale px-1 text-[10px]">{timeline.tool_invocations.length}</span>
                      ) : null}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-2 pb-1">
                  <span
                    className={cn(
                      "inline-flex items-center gap-1 text-[10.5px] font-medium",
                      stream.connected ? "text-emerald-600" : "text-slate-500",
                    )}
                    title={stream.error ?? undefined}
                  >
                    {stream.connected ? (
                      <>
                        <Wifi className="h-3 w-3 text-success" /> live stream
                      </>
                    ) : stream.error ? (
                      <>
                        <WifiOff className="h-3 w-3 text-amber-500" /> stream retrying
                      </>
                    ) : streamEnabled ? (
                      <>
                        <Loader2 className="h-3 w-3 animate-spin text-slate-400" /> connecting stream
                      </>
                    ) : (
                      <>
                        <CheckCircle2 className="h-3 w-3 text-slate-400" /> stream complete
                      </>
                    )}
                  </span>
                  <span className="mono text-[10.5px] text-slate-400">{events.length} events</span>
                </div>
              </div>

              <div className="flex items-center gap-1 overflow-x-auto py-2.5 no-scrollbar">
                {PHASES.map((phase, index) => {
                  const complete = index < phaseIndex;
                  const active = index === phaseIndex && !terminal;
                  return (
                    <div key={phase.key} className="flex flex-1 items-center gap-1">
                      <div
                        className={cn(
                          "flex h-1.5 w-full rounded-full transition-colors",
                          complete ? "bg-steel" : active ? "bg-steel/45" : "bg-slate-200",
                        )}
                        title={phase.label}
                      />
                    </div>
                  );
                })}
              </div>
            </div>

            {tab === "timeline" ? (
              <div className="relative">
                <div
                  ref={feedRef}
                  onScroll={(e) => {
                    const el = e.currentTarget;
                    setAutoScroll(el.scrollHeight - el.scrollTop - el.clientHeight < 80);
                  }}
                  className="max-h-[calc(100vh-320px)] min-h-[440px] overflow-y-auto px-5 py-4"
                >
                  {events.length === 0 ? (
                    <div className="flex flex-col items-center justify-center py-16 text-center">
                      <Spinner className="h-5 w-5" />
                      <p className="mt-3 text-[12.5px] font-medium text-storm">Waiting for the first event</p>
                      <p className="mt-1 max-w-sm text-[11.5px] text-slate-500">
                        The workflow writes every step to the audit timeline as it happens.
                      </p>
                    </div>
                  ) : (
                    <ol className="space-y-0">
                      {events.map((event, index) => (
                        <TimelineEvent key={event.id} event={event} isLast={index === events.length - 1} />
                      ))}
                    </ol>
                  )}
                  <div ref={bottomRef} />
                </div>
                {!autoScroll ? (
                  <button
                    onClick={() => {
                      setAutoScroll(true);
                      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
                    }}
                    className="absolute bottom-4 left-1/2 -translate-x-1/2 rounded-full border border-border bg-white px-3 py-1.5 text-[11px] font-medium text-steel-dark shadow-lift"
                  >
                    Jump to latest
                  </button>
                ) : null}
              </div>
            ) : null}

            {tab === "evidence" ? (
              <div className="max-h-[calc(100vh-320px)] min-h-[440px] overflow-y-auto p-5">
                <EvidenceTab investigation={investigation} toolInvocations={timeline?.tool_invocations ?? []} />
              </div>
            ) : null}

            {tab === "report" ? (
              <div className="max-h-[calc(100vh-320px)] min-h-[440px] overflow-y-auto p-5">
                <ReportTab investigation={investigation} execution={execution} />
              </div>
            ) : null}

            {tab === "conversation" ? (
              <div className="flex max-h-[calc(100vh-320px)] min-h-[440px] flex-col">
                <div className="flex-1 space-y-3 overflow-y-auto p-5">
                  {(timeline?.messages ?? []).length === 0 ? (
                    <EmptyState
                      icon={<MessageSquare className="h-5 w-5" />}
                      title="No messages yet"
                      description="Ask the responder a question or add context. Messages are visible to everyone who can access this request."
                    />
                  ) : (
                    (timeline?.messages ?? []).map((message) => (
                      <div key={message.id} className="rounded-xl border border-border bg-white p-3">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-[12px] font-semibold text-storm">{message.author_name}</p>
                          <div className="flex items-center gap-1.5">
                            <Badge tone="sky">{titleCase(message.author_role)}</Badge>
                            <span className="text-[10px] text-slate-400">{formatDate(message.created_at)}</span>
                          </div>
                        </div>
                        <p className="mt-1 whitespace-pre-wrap break-words text-[12px] leading-relaxed text-slate-600">{message.body}</p>
                      </div>
                    ))
                  )}
                </div>
                {has("request:comment") ? (
                  <div className="border-t border-border p-3">
                    <Textarea
                      value={messageBody}
                      onChange={(e) => setMessageBody(e.target.value)}
                      placeholder="Add context or ask a question…"
                      className="min-h-[72px]"
                      aria-label="Message body"
                    />
                    <div className="mt-2 flex items-center justify-between">
                      <span className="text-[10.5px] text-slate-400">Tenant-scoped, in-app only.</span>
                      <Button size="sm" loading={sendingMessage} onClick={sendMessage} disabled={messageBody.trim().length === 0}>
                        <Send className="h-3.5 w-3.5" /> Send
                      </Button>
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}
          </Card>
        </div>

        {/* --------------------------- RIGHT: gates --------------------------- */}
        <div className="space-y-4 xl:sticky xl:top-[72px] xl:max-h-[calc(100vh-88px)] xl:overflow-y-auto xl:pr-1">
          {approval ? (
            <Card id="approval-card" className={cn("border-l-4", approval.status === "pending" ? "border-l-warning" : approval.status === "approved" ? "border-l-success" : approval.status === "rejected" ? "border-l-critical" : "border-l-steel")}>
              <CardHeader
                title="Human approval"
                subtitle={approval.status === "pending" ? "Sensitive action paused" : `Decision: ${titleCase(approval.status)}`}
                icon={<UserCheck className="h-4 w-4" />}
                action={<Badge tone={approval.risk === "high" || approval.risk === "critical" ? "critical" : "warning"}>{approval.risk}</Badge>}
              />
              <CardBody className="space-y-3 pt-4">
                <div>
                  <p className="text-[13px] font-semibold text-storm">{titleCase(approval.action_type)}</p>
                  <p className="mt-0.5 break-words text-[11.5px] text-slate-500">{approval.target}</p>
                </div>
                <p className="text-[11.5px] leading-relaxed text-slate-600">{approval.reason}</p>
                <div className="space-y-0 rounded-lg bg-ice px-2.5 py-1">
                  <KeyValue label="Expected">{approval.expected_outcome}</KeyValue>
                  <KeyValue label="Side effects">{approval.side_effects}</KeyValue>
                  <KeyValue label="Rollback">{approval.rollback}</KeyValue>
                  <KeyValue label="Params hash">
                    <span className="mono">{approval.params_hash.slice(0, 14)}…</span>
                  </KeyValue>
                </div>
                <div>
                  <p className="label mb-1">Exact parameters</p>
                  <pre className="mono max-h-28 overflow-auto rounded-lg border border-border bg-white p-2 text-[10px] leading-relaxed text-storm">
                    {JSON.stringify(approval.params, null, 2)}
                  </pre>
                </div>

                {approval.status === "pending" ? (
                  approval.can_decide ? (
                    <div className="grid grid-cols-2 gap-2">
                      <Button size="sm" onClick={() => { setDecisionNote(""); setDecisionError(null); setDecisionOpen("approve"); }}>
                        <ShieldCheck className="h-3.5 w-3.5" /> Approve
                      </Button>
                      <Button size="sm" variant="danger" onClick={() => { setDecisionNote(""); setDecisionError(null); setDecisionOpen("reject"); }}>
                        <XCircle className="h-3.5 w-3.5" /> Reject
                      </Button>
                      <Button size="sm" variant="outline" className="col-span-2" onClick={() => { setDecisionNote(""); setDecisionError(null); setDecisionOpen("request_changes"); }}>
                        <RefreshCw className="h-3.5 w-3.5" /> Request changes
                      </Button>
                    </div>
                  ) : (
                    <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] text-amber-800">
                      <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      {blockedCopy}
                    </div>
                  )
                ) : (
                  <div className="rounded-lg bg-ice px-2.5 py-2 text-[11px] text-slate-600">
                    <p>
                      <span className="font-medium text-storm">{approval.decided_by_name ?? "—"}</span>{" "}
                      {approval.decided_at ? `· ${formatDate(approval.decided_at)}` : ""}
                    </p>
                    {approval.decision_note ? <p className="mt-1 italic">“{approval.decision_note}”</p> : null}
                  </div>
                )}
              </CardBody>
            </Card>
          ) : null}

          {!approval ? (
            <Card className="border-l-4 border-l-steel">
              <CardHeader
                title="Approval gate"
                subtitle="Mandatory human control"
                icon={<ShieldCheck className="h-4 w-4" />}
                action={<Badge tone="steel">always on</Badge>}
              />
              <CardBody className="space-y-2 pt-4">
                <p className="text-[11.5px] leading-relaxed text-slate-600">
                  If the agents propose a state-changing action, the workflow pauses here and the exact
                  parameters are sent to an authorised administrator or approver in{" "}
                  {user?.org_name ?? "your organisation"}. Nothing executes automatically, and a requester
                  can never approve their own action.
                </p>
                <div className="rounded-lg bg-ice px-2.5 py-2 text-[11px] text-slate-600">
                  <p className="flex items-center gap-1.5 font-medium text-storm">
                    <ShieldCheck className="h-3.5 w-3.5" /> No approval request yet
                  </p>
                  <p className="mt-0.5">This card turns amber the moment a decision is required.</p>
                </div>
              </CardBody>
            </Card>
          ) : null}

          <Card>
            <CardHeader
              title="Lifecycle"
              subtitle="Every transition is persisted"
              icon={<GitBranch className="h-4 w-4" />}
              action={<LifecycleBadge status={investigation.lifecycle_status} />}
            />
            <CardBody className="pt-3">
              {(timeline?.transitions ?? []).length === 0 ? (
                <p className="text-[11.5px] text-slate-500">No lifecycle transitions recorded yet.</p>
              ) : (
                <ol className="space-y-2">
                  {(timeline?.transitions ?? []).map((transition) => (
                    <li key={transition.id} className="flex gap-2.5">
                      <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-steel" />
                      <div className="min-w-0">
                        <p className="text-[11.5px] font-medium text-storm">
                          {transition.from_status ? `${titleCase(transition.from_status.replace(/_/g, " "))} → ` : ""}
                          {titleCase(transition.to_status.replace(/_/g, " "))}
                        </p>
                        {transition.note ? <p className="text-[11px] leading-relaxed text-slate-600">{transition.note}</p> : null}
                        <p className="mt-0.5 text-[10px] text-slate-400">
                          {transition.actor_name ?? "System"} · {formatDate(transition.created_at)}
                        </p>
                      </div>
                    </li>
                  ))}
                </ol>
              )}
            </CardBody>
          </Card>

          {has("investigation:assign") ? (
            <Card>
              <CardHeader title="Assignment" subtitle="Responder scope and priority" icon={<Users className="h-4 w-4" />} />
              <CardBody className="space-y-2.5 pt-4">
                <div>
                  <Label htmlFor="assignee">Assignee</Label>
                  <Select id="assignee" value={assignValue} onChange={(e) => setAssignValue(e.target.value)}>
                    <option value="">Unassigned</option>
                    {assignees.map((member) => (
                      <option key={member.id} value={member.id}>{member.name}</option>
                    ))}
                  </Select>
                </div>
                <div>
                  <Label htmlFor="priority">Priority</Label>
                  <Select id="priority" value={priorityValue} onChange={(e) => setPriorityValue(e.target.value)}>
                    {["low", "medium", "high", "critical"].map((value) => (
                      <option key={value} value={value}>{titleCase(value)}</option>
                    ))}
                  </Select>
                </div>
                <Button size="sm" className="w-full" loading={savingAssignment} onClick={saveAssignment}>
                  Save assignment
                </Button>
              </CardBody>
            </Card>
          ) : null}

          {awaitingClarification ? (
            <div id="clarification-card" ref={clarificationCardRef}>
            <Card
              className="border-l-4 border-l-warning shadow-[0_0_0_4px_rgba(251,191,36,0.12)]"
            >
              <CardHeader title="Clarification required" subtitle="The request was genuinely ambiguous" icon={<MessageSquareWarning className="h-4 w-4" />} action={<Badge tone="warning">action needed</Badge>} />
              <CardBody className="space-y-2 pt-4">
                <p className="text-[11.5px] leading-relaxed text-slate-600">
                  {investigation.interpretation?.clarification_question ||
                    "Add the specific service, symptom or business impact so the investigation can proceed safely."}
                </p>
                <Textarea
                  id="clarification-input"
                  value={clarification}
                  onChange={(e) => setClarification(e.target.value)}
                  placeholder="e.g. The login page returns HTTP 500 for all employees since 08:30 UTC."
                  className="min-h-[84px]"
                  aria-label="Clarification answer"
                />
                <Button size="sm" className="w-full" loading={busy === "clarify"} onClick={submitClarification} disabled={clarification.trim().length < 8}>
                  Submit clarification
                </Button>
              </CardBody>
            </Card>
            </div>
          ) : null}

          <Card>
            <CardHeader
              title="Verification"
              subtitle="Deterministic claim checking"
              icon={<ShieldCheck className="h-4 w-4" />}
              action={
                (verification.claims?.length ?? 0) > 0 ? (
                  <button onClick={() => setClaimsOpen(true)} className="text-[11px] font-medium text-steel-dark hover:text-storm">
                    Inspect claims
                  </button>
                ) : undefined
              }
            />
            <CardBody className="pt-4">
              {verification.total ? (
                <VerificationSummary verification={verification} />
              ) : (
                <p className="text-[11.5px] text-slate-500">Claims appear after the resolution agent produces a recommendation.</p>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Resolution state" subtitle="Recommended vs executed vs verified" icon={<ClipboardCheck className="h-4 w-4" />} />
            <CardBody className="space-y-3 pt-4">
              <div className="flex items-center justify-between">
                <span className="text-[11.5px] text-slate-500">Overall</span>
                <ResolutionBadge status={investigation.resolution_status} />
              </div>
              <div className="rounded-lg border border-border p-2.5">
                <p className="flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-slate-500">
                  <Sparkles className="h-3 w-3" /> Recommended
                </p>
                <p className="mt-1 text-[11.5px] leading-relaxed text-storm">
                  {(report.recommended_remediation?.summary as string) || "No remediation recommended yet."}
                </p>
              </div>
              <div className="rounded-lg border border-border p-2.5">
                <p className="flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-slate-500">
                  <Zap className="h-3 w-3" /> Executed
                </p>
                {execution ? (
                  <div className="mt-1 space-y-1">
                    <p className="text-[11.5px] leading-relaxed text-storm">
                      {execution.tool_name} · <span className="mono">{execution.status}</span>
                    </p>
                    {execution.is_demo ? <Badge tone="warning">demo adapter</Badge> : <Badge tone="success">live call</Badge>}
                  </div>
                ) : (
                  <p className="mt-1 text-[11.5px] text-slate-500">Nothing executed.</p>
                )}
              </div>
              <div className="rounded-lg border border-border p-2.5">
                <p className="flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-slate-500">
                  <CheckCircle2 className="h-3 w-3" /> Verified
                </p>
                <p className="mt-1 text-[11.5px] leading-relaxed text-storm">
                  {execution?.verification?.verified
                    ? execution.verification.detail || "Verified by read-back."
                    : execution
                      ? "Not verified. This is not claimed as a resolution."
                      : "Verification requires a real executed action."}
                </p>
              </div>
            </CardBody>
          </Card>

          {investigation.error ? (
            <Card className="border-l-4 border-l-critical">
              <CardBody className="p-4">
                <p className="flex items-center gap-1.5 text-[12px] font-semibold text-critical">
                  <AlertTriangle className="h-4 w-4" /> Workflow error
                </p>
                <p className="mt-1 break-words text-[11.5px] leading-relaxed text-slate-600">
                  {investigation.error.message ?? String(investigation.error)}
                </p>
              </CardBody>
            </Card>
          ) : null}
        </div>
      </div>

      {/* Decision dialog */}
      <Dialog
        open={decisionOpen !== null}
        onClose={() => (decisionBusy ? undefined : setDecisionOpen(null))}
        title={decisionOpen === "approve" ? "Approve this action" : decisionOpen === "reject" ? "Reject this action" : "Request changes"}
        description={
          decisionOpen === "approve"
            ? "The exact parameters shown will be executed and then verified by read-back."
            : decisionOpen === "reject"
              ? "A reason is mandatory; the workflow will stop without executing anything."
              : "The workflow replans with your modification request. Nothing executes."
        }
      >
        <div className="space-y-3">
          {approval ? (
            <div className="rounded-lg bg-ice px-3 py-2 text-[11.5px] text-slate-600">
              <span className="font-medium text-storm">{titleCase(approval.action_type)}</span> on{" "}
              <span className="font-mono text-[11px]">{approval.target}</span>
            </div>
          ) : null}
          <div>
            <Label htmlFor="decision-note" hint={decisionOpen === "reject" ? "required" : "optional"}>
              {decisionOpen === "request_changes" ? "What should change?" : "Decision note"}
            </Label>
            <Textarea
              id="decision-note"
              value={decisionNote}
              onChange={(e) => setDecisionNote(e.target.value)}
              placeholder={
                decisionOpen === "reject"
                  ? "Explain why the evidence does not justify this action…"
                  : decisionOpen === "request_changes"
                    ? "Reduce blast radius, change the target or add a verification step…"
                    : "Reviewed the evidence and approve for remediation."
              }
              className="min-h-[90px]"
            />
          </div>
          {decisionError ? <ErrorNotice title="Decision failed" message={decisionError} /> : null}
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={() => setDecisionOpen(null)} disabled={decisionBusy}>
            Cancel
          </Button>
          <Button
            size="sm"
            variant={decisionOpen === "reject" ? "danger" : decisionOpen === "request_changes" ? "secondary" : "primary"}
            loading={decisionBusy}
            disabled={decisionOpen === "reject" && decisionNote.trim().length < 3}
            onClick={() => decisionOpen && decide(decisionOpen)}
          >
            {decisionOpen === "approve" ? "Confirm approval" : decisionOpen === "reject" ? "Reject action" : "Request changes"}
          </Button>
        </div>
      </Dialog>

      {/* Claims dialog */}
      <Dialog open={claimsOpen} onClose={() => setClaimsOpen(false)} title="Claim-level verification" description="Every factual claim is checked for citation existence, content overlap and contradiction." width="max-w-3xl">
        <div className="space-y-0">
          {(verification.claims ?? []).map((claim) => (
            <ClaimRow key={claim.claim_id} claim={claim as ClaimVerification} />
          ))}
        </div>
      </Dialog>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Evidence tab                                                               */
/* -------------------------------------------------------------------------- */
function approvalBlockedCopy(approval: Approval, orgName: string): string {
  switch (approval.decision_blocked_reason) {
    case "separation_of_duties":
      return `You raised this request, so separation of duties prevents you from approving it. Another administrator or approver in ${orgName} must decide.`;
    case "risk_ceiling":
      return `Your role cannot decide a ${approval.risk}-risk action. An authorised administrator or approver in ${orgName} must act.`;
    case "missing_permission":
      return "Your account does not have approval permission. An administrator or approver must decide.";
    default:
      return `Waiting for an authorised administrator or approver in ${orgName} to approve the exact parameters.`;
  }
}

function EvidenceTab({ investigation, toolInvocations }: { investigation: Investigation; toolInvocations: ToolInvocation[] }) {
  const knowledge = investigation.report?.retrieved_knowledge ?? [];
  const [filter, setFilter] = useState<"all" | "knowledge" | "tool">("all");

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-[13px] font-semibold text-storm">Evidence ledger</h3>
          <p className="text-[11px] text-slate-500">Retrieved documents and real tool output. Fictional sources are labelled.</p>
        </div>
        <div className="flex rounded-lg bg-ice p-0.5">
          {(["all", "knowledge", "tool"] as const).map((key) => (
            <button
              key={key}
              onClick={() => setFilter(key)}
              className={cn(
                "rounded-md px-2.5 py-1 text-[11px] font-medium capitalize transition-colors",
                filter === key ? "bg-white text-storm shadow-card" : "text-slate-500 hover:text-storm",
              )}
            >
              {key}
            </button>
          ))}
        </div>
      </div>

      {filter !== "tool" && knowledge.length > 0 ? (
        <section>
          <SectionTitle>
            <span className="inline-flex items-center gap-1.5">
              <BookOpen className="h-3 w-3" /> Enterprise knowledge ({knowledge.length})
            </span>
          </SectionTitle>
          <div className="space-y-2">
            {knowledge.map((item: any) => (
              <EvidenceCard
                key={item.evidence_id ?? item.chunk_id ?? item.label}
                label={item.title ?? item.document_title ?? item.label ?? "Knowledge chunk"}
                kind="knowledge"
                score={typeof item.score === "number" ? item.score : undefined}
                isDemo={item.is_fictional ?? item.is_demo}
                meta={item.category ? `${item.category} · ${item.label ?? ""}` : item.label}
                body={item.text}
              />
            ))}
          </div>
        </section>
      ) : null}

      {filter !== "knowledge" ? (
        <section>
          <SectionTitle>
            <span className="inline-flex items-center gap-1.5">
              <Terminal className="h-3 w-3" /> Tool invocations ({toolInvocations.length})
            </span>
          </SectionTitle>
          {toolInvocations.length === 0 ? (
            <p className="rounded-lg border border-border bg-ice px-3 py-3 text-[11.5px] text-slate-500">
              No tools have been invoked yet.
            </p>
          ) : (
            <div className="space-y-2">
              {toolInvocations.map((tool) => (
                <ToolCard key={tool.id} tool={tool} />
              ))}
            </div>
          )}
        </section>
      ) : null}
    </div>
  );
}

function ToolCard({ tool }: { tool: ToolInvocation }) {
  const [open, setOpen] = useState(false);
  const ok = tool.status === "success";
  return (
    <div className={cn("rounded-xl border bg-white p-3", ok ? "border-border" : "border-amber-200")}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mono text-[11.5px] font-medium text-storm">{tool.tool_name}</span>
            <Badge tone={ok ? "success" : tool.status === "timeout" || tool.status === "retried" ? "warning" : "critical"}>
              {tool.status}
            </Badge>
            {tool.is_demo ? <Badge tone="warning">demo</Badge> : <Badge tone="sky">live api</Badge>}
            <Badge tone="neutral">{tool.phase}</Badge>
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            {tool.latency_ms !== null ? `${tool.latency_ms} ms` : "latency unavailable"}
            {tool.attempts > 1 ? ` · ${tool.attempts} attempts` : ""}
            {tool.risk !== "none" ? ` · risk: ${tool.risk}` : ""}
          </p>
        </div>
        <button onClick={() => setOpen((v) => !v)} className="rounded p-1 text-slate-400 hover:bg-ice hover:text-storm" aria-label="Toggle tool detail">
          <ChevronRight className={cn("h-4 w-4 transition-transform", open && "rotate-90")} />
        </button>
      </div>
      {tool.error ? <p className="mt-1.5 text-[11.5px] text-critical">{tool.error}</p> : null}
      {open ? (
        <div className="mt-2 grid gap-2">
          <div>
            <p className="label mb-1">Arguments</p>
            <pre className="mono max-h-32 overflow-auto rounded-lg bg-ice p-2 text-[10px] leading-relaxed">{JSON.stringify(tool.args, null, 2)}</pre>
          </div>
          <div>
            <p className="label mb-1">Output</p>
            <pre className="mono max-h-44 overflow-auto rounded-lg bg-ice p-2 text-[10px] leading-relaxed">{JSON.stringify(tool.output, null, 2)}</pre>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Report tab                                                                 */
/* -------------------------------------------------------------------------- */
function ReportTab({ investigation, execution }: { investigation: Investigation; execution: Execution | null }) {
  const report = investigation.report ?? {};
  if (!report.executive_summary && !report.technical_summary) {
    return (
      <EmptyState
        icon={<FileText className="h-5 w-5" />}
        title="Report not ready"
        description="The report is generated after verification and, when required, after the human approval gate."
      />
    );
  }

  const remediation = report.recommended_remediation ?? {};
  const immediate = remediation.immediate_mitigation ?? [];
  const permanent = remediation.permanent_fix ?? [];
  const citations = report.citations ?? [];

  return (
    <article className="space-y-5">
      <header className="rounded-xl border border-border bg-ice p-4">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={investigation.severity} size="lg" />
          <ResolutionBadge status={report.resolution_status ?? investigation.resolution_status} />
          <Badge tone="neutral">{investigation.mode} mode</Badge>
          {report.generated_at ? <span className="mono text-[10.5px] text-slate-500">{formatDate(report.generated_at)}</span> : null}
        </div>
        <h3 className="mt-2 text-[15px] font-semibold text-storm-deep">Executive summary</h3>
        <p className="mt-1 whitespace-pre-wrap text-[12.5px] leading-relaxed text-slate-700">{report.executive_summary}</p>
        {report.business_impact ? (
          <p className="mt-2 rounded-lg bg-white px-3 py-2 text-[11.5px] leading-relaxed text-slate-600">
            <span className="font-semibold text-storm">Business impact:</span> {report.business_impact}
          </p>
        ) : null}
      </header>

      {report.technical_summary ? (
        <section>
          <SectionTitle>Technical summary</SectionTitle>
          <p className="whitespace-pre-wrap text-[12.5px] leading-relaxed text-slate-700">{report.technical_summary}</p>
        </section>
      ) : null}

      {report.root_cause_statement ? (
        <section>
          <SectionTitle>Root cause</SectionTitle>
          <div className="rounded-xl border border-border p-3">
            <p className="text-[12.5px] leading-relaxed text-storm">{report.root_cause_statement}</p>
            <p className="mt-1 text-[10.5px] text-slate-500">
              {report.root_cause_confirmed ? "Confirmed by evidence." : "Leading hypothesis — not confirmed."}
            </p>
          </div>
        </section>
      ) : null}

      <section>
        <SectionTitle>
          <span className="inline-flex items-center gap-1.5">
            <Sparkles className="h-3 w-3" /> Recommended remediation
          </span>
        </SectionTitle>
        {remediation.summary ? <p className="mb-2 text-[12px] leading-relaxed text-slate-600">{remediation.summary}</p> : null}
        <div className="space-y-2">
          {immediate.map((step) => (
            <div key={`i-${step.order}`} className="rounded-xl border border-border p-3">
              <div className="flex items-center justify-between gap-2">
                <p className="text-[12.5px] font-medium text-storm">{step.order}. {step.title}</p>
                <Badge tone={step.risk === "high" ? "critical" : step.risk === "medium" ? "warning" : "neutral"}>{step.risk} risk</Badge>
              </div>
              <p className="mt-1 text-[11.5px] leading-relaxed text-slate-600">{step.description}</p>
              <p className="mt-1 text-[10.5px] text-slate-500">Owner: {step.owner} · Verify: {step.verification}</p>
            </div>
          ))}
          {permanent.length > 0 ? (
            <div className="rounded-xl border border-border bg-ice p-3">
              <p className="label mb-1.5">Permanent fix</p>
              <ul className="space-y-1">
                {permanent.map((step) => (
                  <li key={`p-${step.order}`} className="text-[11.5px] leading-relaxed text-slate-600">
                    <span className="font-medium text-storm">{step.title}:</span> {step.description}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      </section>

      <section className="grid gap-2 sm:grid-cols-3">
        <div className="rounded-xl border border-border p-3">
          <p className="label flex items-center gap-1"><Sparkles className="h-3 w-3" /> Recommended</p>
          <p className="mt-1 text-[11.5px] text-slate-600">{remediation.summary ? "See steps above" : "None"}</p>
        </div>
        <div className="rounded-xl border border-border p-3">
          <p className="label flex items-center gap-1"><Zap className="h-3 w-3" /> Executed</p>
          <p className="mt-1 text-[11.5px] text-slate-600">
            {execution ? `${execution.tool_name} (${execution.status})` : "No action executed"}
          </p>
        </div>
        <div className="rounded-xl border border-border p-3">
          <p className="label flex items-center gap-1"><CheckCircle2 className="h-3 w-3" /> Verified</p>
          <p className="mt-1 text-[11.5px] text-slate-600">
            {execution?.verification?.verified ? "Yes, by read-back" : "Not verified"}
          </p>
        </div>
      </section>

      {report.remaining_risks?.length ? (
        <section>
          <SectionTitle>Remaining risks</SectionTitle>
          <ul className="list-inside list-disc space-y-1 text-[12px] leading-relaxed text-slate-600">
            {report.remaining_risks.map((risk, i) => (
              <li key={i}>{risk}</li>
            ))}
          </ul>
        </section>
      ) : null}

      {citations.length > 0 ? (
        <section>
          <SectionTitle>Citations</SectionTitle>
          <div className="space-y-1.5">
            {citations.map((citation, i) => (
              <div key={i} className="flex items-start gap-2 rounded-lg border border-border px-2.5 py-2">
                <BookOpen className="mt-0.5 h-3 w-3 shrink-0 text-steel-dark" />
                <div className="min-w-0">
                  <p className="text-[11.5px] font-medium text-storm">{citation.label}</p>
                  {citation.title ? <p className="text-[10.5px] text-slate-500">{citation.title}</p> : null}
                </div>
                {citation.is_demo ? <Badge tone="warning" className="ml-auto shrink-0">demo</Badge> : null}
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {report.execution_verification?.detail ? (
        <section>
          <SectionTitle>Execution verification</SectionTitle>
          <div className="rounded-xl border border-border bg-ice p-3 text-[11.5px] leading-relaxed text-slate-600">
            {report.execution_verification.detail}
          </div>
        </section>
      ) : null}
    </article>
  );
}
