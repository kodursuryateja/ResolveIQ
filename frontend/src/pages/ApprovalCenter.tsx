import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRight,
  CheckCircle2,
  Clock3,
  Filter,
  Inbox,
  RefreshCw,
  ShieldCheck,
  ShieldX,
  UserCheck,
  XCircle,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  CardBody,
  Dialog,
  EmptyState,
  ErrorNotice,
  Label,
  Skeleton,
  Textarea,
} from "../components/ui/primitives";
import { KeyValue } from "../components/domain";
import { api, ApiError } from "../lib/api";
import { cn, formatDate, formatDateTime, titleCase } from "../lib/format";
import type { Approval } from "../lib/types";

type View = "pending" | "history";

const RISK_TONE: Record<string, "critical" | "warning" | "sky" | "neutral"> = {
  critical: "critical",
  high: "critical",
  medium: "warning",
  low: "sky",
  none: "neutral",
};

function statusTone(status: string): "warning" | "success" | "critical" | "neutral" | "sky" {
  if (status === "pending") return "warning";
  if (status === "approved") return "success";
  if (status === "rejected") return "critical";
  if (status === "changes_requested") return "sky";
  return "neutral";
}

function priorityTone(priority: string | null): "critical" | "warning" | "sky" | "neutral" {
  if (!priority) return "neutral";
  const value = priority.toLowerCase();
  if (value === "critical" || value === "urgent" || value === "p1") return "critical";
  if (value === "high" || value === "p2") return "warning";
  if (value === "medium" || value === "p3") return "sky";
  return "neutral";
}

/** Explain exactly why the server will not accept a decision from this user. */
function decisionBlockedCopy(approval: Approval): string {
  switch (approval.decision_blocked_reason) {
    case "separation_of_duties":
      return "Separation of duties: you raised this request, so a different approver or administrator must decide it.";
    case "risk_ceiling":
      return `Your role can review this ${approval.risk}-risk request but cannot approve it. A role with higher approval authority must decide it.`;
    case "missing_permission":
      return "Your role does not include approval decision permission. Ask an administrator if you need it.";
    case "tenant_scope":
      return "This request belongs to another organisation and cannot be decided from this account.";
    case "request_unavailable":
      return "The underlying request is no longer available.";
    default:
      return "This request is no longer awaiting a decision.";
  }
}

export function ApprovalCenterPage() {
  const [view, setView] = useState<View>("pending");
  const [items, setItems] = useState<Approval[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<null | "approve" | "reject" | "request_changes">(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [dialogError, setDialogError] = useState<string | null>(null);
  const detailRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const status = view === "pending" ? "pending" : "all";
      const rows = await api<Approval[]>(`/approvals?status=${status}&limit=100`);
      const visible = view === "history" ? rows.filter((row) => row.status !== "pending") : rows;
      setItems(visible);
      setSelectedId((current) => {
        if (current && visible.some((r) => r.id === current)) return current;
        return visible[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load approvals");
    } finally {
      setLoading(false);
    }
  }, [view]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load]);

  const selected = useMemo(() => items.find((item) => item.id === selectedId) ?? null, [items, selectedId]);

  const openDetails = (id: string) => {
    setSelectedId(id);
    window.setTimeout(() => detailRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 40);
  };

  const decide = async (decision: "approve" | "reject" | "request_changes") => {
    if (!selected) return;
    setBusy(true);
    setDialogError(null);
    try {
      await api<Approval>(`/approvals/${selected.id}/decision`, {
        method: "POST",
        body: {
          decision,
          note: note.trim() || null,
          modification_request: decision === "request_changes" ? note.trim() : null,
          expected_params_hash: selected.params_hash,
        },
      });
      setDialog(null);
      setNote("");
      await load();
    } catch (err) {
      setDialogError(err instanceof ApiError ? err.message : "Decision failed");
    } finally {
      setBusy(false);
    }
  };

  const startDecision = (decision: "approve" | "reject" | "request_changes") => {
    setNote("");
    setDialogError(null);
    setDialog(decision);
  };

  const quickDecision = (id: string, decision: "approve" | "reject") => {
    setSelectedId(id);
    startDecision(decision);
  };

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Approval Center"
        title="Approval Center"
        description="Review and manage pending action requests."
        actions={
          <Button variant="outline" size="sm" onClick={() => void load()} loading={loading}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </Button>
        }
      />

      {error ? <ErrorNotice message={error} onRetry={load} className="mb-4" /> : null}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-border bg-white p-0.5">
          {(["pending", "history"] as View[]).map((value) => (
            <button
              key={value}
              onClick={() => setView(value)}
              className={cn(
                "rounded-md px-3 py-1.5 text-[12px] font-medium transition-colors",
                view === value ? "bg-storm text-white" : "text-slate-500 hover:bg-ice hover:text-storm",
              )}
              aria-pressed={view === value}
            >
              {value === "pending" ? "Pending Approvals" : "Approval History"}
              {value === "pending" && !loading && items.length > 0 ? (
                <span
                  className={cn(
                    "ml-1.5 rounded-full px-1.5 text-[10px]",
                    view === value ? "bg-white/20" : "bg-amber-100 text-amber-700",
                  )}
                >
                  {items.length}
                </span>
              ) : null}
            </button>
          ))}
        </div>
        <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
          <Filter className="h-3 w-3" /> {items.length} request{items.length === 1 ? "" : "s"}
        </span>
      </div>

      <Card className="mb-4 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-border bg-ice/60 text-[10.5px] uppercase tracking-wide text-slate-500">
                <th className="px-2.5 py-2.5 font-semibold">Request ID</th>
                <th className="px-2.5 py-2.5 font-semibold">Request title</th>
                <th className="px-2.5 py-2.5 font-semibold">Raised by</th>
                <th className="px-2.5 py-2.5 font-semibold">Submitted at</th>
                <th className="px-2.5 py-2.5 font-semibold">Approval requested at</th>
                <th className="px-2.5 py-2.5 font-semibold">Priority</th>
                <th className="px-2.5 py-2.5 font-semibold">Risk level</th>
                <th className="px-2.5 py-2.5 font-semibold">Status</th>
                <th className="px-2.5 py-2.5 text-right font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                [0, 1, 2].map((i) => (
                  <tr key={i} className="border-b border-border last:border-0">
                    <td colSpan={9} className="px-3 py-2">
                      <Skeleton className="h-10 w-full" />
                    </td>
                  </tr>
                ))
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={9}>
                    <EmptyState
                      icon={<CheckCircle2 className="h-5 w-5" />}
                      title={view === "pending" ? "No pending approvals" : "No approval history yet"}
                      description={
                        view === "pending"
                          ? "When a sensitive action needs authorisation, it appears here for review."
                          : "Completed approvals and their decisions will be listed here."
                      }
                    />
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr
                    key={item.id}
                    onClick={() => openDetails(item.id)}
                    className={cn(
                      "cursor-pointer border-b border-border text-[12px] transition-colors last:border-0 hover:bg-ice/50",
                      selectedId === item.id && "bg-sky-pale/40",
                    )}
                  >
                    <td className="whitespace-nowrap px-2.5 py-3 align-top">
                      <span className="mono text-[11px] text-storm">{item.request_id ?? item.incident_key ?? "—"}</span>
                    </td>
                    <td className="max-w-[220px] px-2.5 py-3 align-top">
                      <p className="truncate font-medium text-storm-deep">{item.request_title ?? titleCase(item.action_type)}</p>
                      <p className="truncate text-[10.5px] text-slate-500">{item.proposed_action ?? item.target}</p>
                    </td>
                    <td className="px-2.5 py-3 align-top">
                      <p className="font-medium text-storm">{item.requester_name ?? "Unknown requester"}</p>
                      <p className="truncate text-[10.5px] text-slate-500">{item.requester_job_title ?? item.requester_org ?? "—"}</p>
                    </td>
                    <td className="px-2.5 py-3 align-top text-[11.5px] text-slate-600">
                      {formatDate(item.request_submitted_at)}
                    </td>
                    <td className="px-2.5 py-3 align-top text-[11.5px] text-slate-600">
                      {formatDate(item.approval_requested_at ?? item.requested_at)}
                    </td>
                    <td className="px-2.5 py-3 align-top">
                      {item.request_priority ? (
                        <Badge tone={priorityTone(item.request_priority)}>{titleCase(item.request_priority)}</Badge>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                    <td className="px-2.5 py-3 align-top">
                      <Badge tone={RISK_TONE[item.risk] ?? "neutral"}>{titleCase(item.risk)}</Badge>
                    </td>
                    <td className="px-2.5 py-3 align-top">
                      <Badge tone={statusTone(item.status)}>{titleCase(item.status)}</Badge>
                      {item.status !== "pending" && item.request_status ? (
                        <p className="mt-1 whitespace-nowrap text-[10px] text-slate-500">
                          Request: {titleCase(item.request_status)}
                        </p>
                      ) : null}
                    </td>
                    <td className="px-2.5 py-3 align-top">
                      <div className="flex flex-wrap justify-end gap-1.5">
                        {item.status === "pending" && item.can_decide ? (
                          <>
                            <Button
                              size="sm"
                              onClick={(event) => {
                                event.stopPropagation();
                                quickDecision(item.id, "approve");
                              }}
                            >
                              <ShieldCheck className="h-3.5 w-3.5" /> Approve
                            </Button>
                            <Button
                              size="sm"
                              variant="danger"
                              onClick={(event) => {
                                event.stopPropagation();
                                quickDecision(item.id, "reject");
                              }}
                            >
                              <XCircle className="h-3.5 w-3.5" /> Reject
                            </Button>
                          </>
                        ) : null}
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={(event) => {
                            event.stopPropagation();
                            openDetails(item.id);
                          }}
                        >
                          View details
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      <div ref={detailRef}>
        <AnimatePresence mode="wait">
          {selected ? (
            <motion.div key={selected.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <Card>
                <div className="border-b border-border px-5 py-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="label">Approval Details</p>
                      <h3 className="mt-1 text-[18px] font-semibold text-storm-deep">
                        {selected.request_title ?? titleCase(selected.action_type)}
                      </h3>
                      <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px] text-slate-500">
                        <span>
                          Raised by <span className="font-medium text-storm">{selected.requester_name ?? "Unknown requester"}</span>
                        </span>
                        <span className="mono text-storm">{selected.request_id ?? selected.incident_key ?? "—"}</span>
                        <span>Submitted {formatDateTime(selected.request_submitted_at)}</span>
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={statusTone(selected.status)}>{titleCase(selected.status)}</Badge>
                      <Badge tone={RISK_TONE[selected.risk] ?? "neutral"}>{titleCase(selected.risk)} risk</Badge>
                      <Link to={`/investigations/${selected.investigation_id}`}>
                        <Button variant="outline" size="sm">
                          Open request <ArrowRight className="h-3.5 w-3.5" />
                        </Button>
                      </Link>
                    </div>
                  </div>
                </div>

                <CardBody className="space-y-5">
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-xl border border-border p-3">
                      <p className="label">Requester</p>
                      <p className="mt-1 text-[12.5px] font-medium text-storm">{selected.requester_name ?? "Unknown requester"}</p>
                      <p className="text-[11px] text-slate-500">{selected.requester_job_title ?? "—"}</p>
                      {selected.requester_email ? <p className="mt-0.5 break-all text-[10.5px] text-slate-500">{selected.requester_email}</p> : null}
                    </div>
                    <div className="rounded-xl border border-border p-3">
                      <p className="label">Organisation</p>
                      <p className="mt-1 text-[12.5px] font-medium text-storm">{selected.requester_org ?? "—"}</p>
                      <p className="text-[11px] text-slate-500">Request ID {selected.request_id ?? "—"}</p>
                    </div>
                    <div className="rounded-xl border border-border p-3">
                      <p className="label">Assigned responder</p>
                      <p className="mt-1 flex items-center gap-1.5 text-[12.5px] font-medium text-storm">
                        <UserCheck className="h-3.5 w-3.5 text-steel-dark" /> {selected.assigned_responder_name ?? "Unassigned"}
                      </p>
                      <p className="text-[11px] text-slate-500">Not the requester</p>
                    </div>
                    <div className="rounded-xl border border-border p-3">
                      <p className="label">Priority</p>
                      <p className="mt-1">
                        {selected.request_priority ? (
                          <Badge tone={priorityTone(selected.request_priority)}>{titleCase(selected.request_priority)}</Badge>
                        ) : (
                          <span className="text-[12.5px] text-storm">Not set</span>
                        )}
                      </p>
                      <p className="mt-1 text-[11px] text-slate-500">{formatDateTime(selected.request_submitted_at)}</p>
                    </div>
                  </div>

                  <div className="rounded-xl border border-border p-4">
                    <p className="label mb-1">Proposed action</p>
                    <p className="text-[13px] font-medium text-storm-deep">
                      {selected.proposed_action ?? `${titleCase(selected.action_type)}: ${selected.target}`}
                    </p>
                    <p className="mt-1 break-all text-[11.5px] text-slate-500">
                      {titleCase(selected.action_type)} · {selected.tool_name} · <span className="mono">{selected.target}</span>
                    </p>
                  </div>

                  <div>
                    <p className="label mb-1">Why this action</p>
                    <p className="text-[12.5px] leading-relaxed text-slate-700">{selected.reason || "—"}</p>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="rounded-xl border border-border p-3">
                      <p className="label">Expected outcome</p>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-storm">{selected.expected_outcome || "—"}</p>
                    </div>
                    <div className="rounded-xl border border-border p-3">
                      <p className="label">Side effects</p>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-storm">{selected.side_effects || "—"}</p>
                    </div>
                    <div className="rounded-xl border border-border p-3">
                      <p className="label">Rollback</p>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-storm">{selected.rollback || "—"}</p>
                    </div>
                    <div className="rounded-xl border border-border p-3">
                      <p className="label">Integrity hash</p>
                      <p className="mono mt-1 break-all text-[10.5px] text-slate-600">{selected.params_hash}</p>
                    </div>
                  </div>

                  {Array.isArray(selected.evidence) && selected.evidence.length > 0 ? (
                    <div>
                      <p className="label mb-1">Supporting evidence</p>
                      <div className="space-y-1.5">
                        {selected.evidence.map((item: any, index: number) => (
                          <div key={index} className="flex items-start gap-2 rounded-lg border border-border px-2.5 py-2">
                            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-steel-dark" />
                            <div className="min-w-0">
                              <p className="text-[11.5px] font-medium text-storm">{item.label ?? item.evidence_id}</p>
                              {item.title ? <p className="text-[10.5px] text-slate-500">{item.title}</p> : null}
                            </div>
                            {item.is_demo ? <Badge tone="warning" className="ml-auto shrink-0">demo</Badge> : null}
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  <div>
                    <p className="label mb-1">Exact action parameters</p>
                    <pre className="mono max-h-48 overflow-auto rounded-xl border border-border bg-ice p-3 text-[10.5px] leading-relaxed text-storm">
                      {JSON.stringify(selected.params, null, 2)}
                    </pre>
                    <p className="mt-1 text-[10.5px] text-slate-400">
                      If these parameters change after you load the request, approval is refused.
                    </p>
                  </div>

                  <div className="grid gap-x-6 gap-y-0 rounded-xl bg-ice px-3 py-2 sm:grid-cols-2">
                    <KeyValue label="Request ID">{selected.request_id ?? "—"}</KeyValue>
                    <KeyValue label="Approval ID">
                      <span className="mono break-all">{selected.id}</span>
                    </KeyValue>
                    <KeyValue label="Submitted at">{formatDateTime(selected.request_submitted_at)}</KeyValue>
                    <KeyValue label="Approval requested at">{formatDateTime(selected.approval_requested_at ?? selected.requested_at)}</KeyValue>
                    <KeyValue label="Assigned responder">{selected.assigned_responder_name ?? "Unassigned"}</KeyValue>
                    <KeyValue label="Decision">
                      {selected.decided_at ? formatDateTime(selected.decided_at) : "Pending review"}
                    </KeyValue>
                    {selected.decided_by_name ? <KeyValue label="Decided by">{selected.decided_by_name}</KeyValue> : null}
                    <KeyValue label="Request status">
                      {selected.request_status ? titleCase(selected.request_status) : "—"}
                    </KeyValue>
                    <KeyValue label="Notifications sent">{selected.notifications_sent}</KeyValue>
                  </div>

                  {selected.decision_note ? (
                    <p className="rounded-lg border border-border bg-white px-3 py-2 text-[11.5px] italic text-slate-600">
                      “{selected.decision_note}”
                    </p>
                  ) : null}

                  {selected.status === "pending" ? (
                    selected.can_decide ? (
                      <div className="flex flex-wrap gap-2 border-t border-border pt-3">
                        <Button size="sm" onClick={() => startDecision("approve")}>
                          <ShieldCheck className="h-4 w-4" /> Approve
                        </Button>
                        <Button size="sm" variant="danger" onClick={() => startDecision("reject")}>
                          <XCircle className="h-4 w-4" /> Reject
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => startDecision("request_changes")}>
                          <RefreshCw className="h-4 w-4" /> Request Changes
                        </Button>
                      </div>
                    ) : (
                      <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-800">
                        <ShieldX className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                        <p>{decisionBlockedCopy(selected)}</p>
                      </div>
                    )
                  ) : (
                    <div className="flex items-start gap-2 rounded-lg border border-border bg-white px-3 py-2 text-[11.5px] text-slate-600">
                      <Clock3 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <p>
                        Decision recorded as <strong>{titleCase(selected.status)}</strong>. Request status is{" "}
                        <strong>{titleCase(selected.request_status ?? "unknown")}</strong>. The decision is preserved in
                        Approval History for audit.
                      </p>
                    </div>
                  )}
                </CardBody>
              </Card>
            </motion.div>
          ) : (
            <Card key="empty">
              <EmptyState
                icon={<Inbox className="h-5 w-5" />}
                title="Select a request"
                description="Choose an approval request above to inspect the requester, evidence and exact parameters."
              />
            </Card>
          )}
        </AnimatePresence>
      </div>

      <Dialog
        open={dialog !== null}
        onClose={() => (busy ? undefined : setDialog(null))}
        title={dialog === "approve" ? "Approve action" : dialog === "reject" ? "Reject action" : "Request changes"}
        description={
          dialog === "approve"
            ? "Approval is bound to the exact parameter hash. Execution is verified afterwards by read-back."
            : dialog === "reject"
              ? "Rejection prevents all execution of this proposed action."
              : "The request is returned for further information or changes before it can be approved."
        }
      >
        <div className="space-y-3">
          <div className="rounded-lg bg-ice px-3 py-2 text-[11.5px] text-slate-600">
            <span className="font-medium text-storm">{selected ? titleCase(selected.action_type) : ""}</span>{" "}
            {selected ? `on ${selected.target}` : ""}
            {selected?.request_id ? <span className="mono ml-2 text-slate-500">{selected.request_id}</span> : null}
          </div>
          <div>
            <Label htmlFor="approval-note" hint={dialog === "reject" ? "required" : "optional"}>
              {dialog === "request_changes" ? "Requested changes" : "Decision reason"}
            </Label>
            <Textarea
              id="approval-note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={dialog === "reject" ? "Explain why this action must not proceed…" : "Reviewed evidence and rationale…"}
              className="min-h-[90px]"
            />
          </div>
          {dialogError ? <ErrorNotice title="Decision failed" message={dialogError} /> : null}
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={() => setDialog(null)} disabled={busy}>
            Cancel
          </Button>
          <Button
            size="sm"
            variant={dialog === "reject" ? "danger" : dialog === "request_changes" ? "secondary" : "primary"}
            loading={busy}
            disabled={dialog === "reject" && note.trim().length < 3}
            onClick={() => dialog && decide(dialog)}
          >
            Confirm
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
