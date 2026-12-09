import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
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
import { KeyValue, SeverityBadge } from "../components/domain";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { cn, formatDate, relativeTime, titleCase } from "../lib/format";
import type { Approval } from "../lib/types";

type StatusFilter = "pending" | "approved" | "rejected" | "changes_requested" | "all";

const RISK_TONE: Record<string, "critical" | "warning" | "sky" | "neutral"> = {
  critical: "critical",
  high: "critical",
  medium: "warning",
  low: "sky",
  none: "neutral",
};

export function ApprovalCenterPage() {
  const { has } = useAuth();
  const [filter, setFilter] = useState<StatusFilter>("pending");
  const [items, setItems] = useState<Approval[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<null | "approve" | "reject" | "request_changes">(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [dialogError, setDialogError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const rows = await api<Approval[]>(`/approvals?status=${filter}&limit=100`);
      setItems(rows);
      setSelectedId((current) => {
        if (current && rows.some((r) => r.id === current)) return current;
        return rows[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load approvals");
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load]);

  const selected = useMemo(() => items.find((item) => item.id === selectedId) ?? null, [items, selectedId]);
  const pendingCount = items.filter((item) => item.status === "pending").length;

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

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Approval center"
        title="Human-in-the-loop decisions"
        description="Every sensitive action is risk classified and blocked until an authorised role approves the exact parameter set. Approval authority is enforced on the server, not in the UI."
        actions={
          <Button variant="outline" size="sm" onClick={() => void load()} loading={loading}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </Button>
        }
      />

      {error ? <ErrorNotice message={error} onRetry={load} className="mb-4" /> : null}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-border bg-white p-0.5">
          {(["pending", "approved", "rejected", "changes_requested", "all"] as StatusFilter[]).map((value) => (
            <button
              key={value}
              onClick={() => setFilter(value)}
              className={cn(
                "rounded-md px-3 py-1.5 text-[12px] font-medium capitalize transition-colors",
                filter === value ? "bg-storm text-white" : "text-slate-500 hover:bg-ice hover:text-storm",
              )}
              aria-pressed={filter === value}
            >
              {value === "all" ? "All" : titleCase(value)}
              {value === "pending" && pendingCount > 0 ? (
                <span className={cn("ml-1.5 rounded-full px-1.5 text-[10px]", filter === value ? "bg-white/20" : "bg-amber-100 text-amber-700")}>
                  {pendingCount}
                </span>
              ) : null}
            </button>
          ))}
        </div>
        <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
          <Filter className="h-3 w-3" /> {items.length} request{items.length === 1 ? "" : "s"}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[380px_minmax(0,1fr)]">
        <div className="space-y-2">
          {loading ? (
            [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24 w-full" />)
          ) : items.length === 0 ? (
            <Card>
              <EmptyState
                icon={<CheckCircle2 className="h-5 w-5" />}
                title={filter === "pending" ? "Nothing waiting on you" : "No requests in this state"}
                description={
                  filter === "pending"
                    ? "When an agent proposes a sensitive action, it pauses here until an authorised human decides."
                    : "No approval requests match this filter."
                }
              />
            </Card>
          ) : (
            items.map((item) => (
              <button
                key={item.id}
                onClick={() => setSelectedId(item.id)}
                className={cn(
                  "w-full rounded-xl border bg-white p-3 text-left transition-all",
                  selectedId === item.id ? "border-steel shadow-card ring-1 ring-steel/20" : "border-border hover:border-steel/40",
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="mono text-[10.5px] text-slate-400">{item.incident_key ?? item.investigation_id.slice(0, 10)}</p>
                    <p className="mt-0.5 truncate text-[12.5px] font-semibold text-storm">{titleCase(item.action_type)}</p>
                    <p className="truncate text-[11px] text-slate-500">{item.target}</p>
                  </div>
                  <Badge tone={RISK_TONE[item.risk] ?? "neutral"}>{item.risk}</Badge>
                </div>
                <div className="mt-2 flex items-center justify-between gap-2">
                  <Badge
                    tone={
                      item.status === "pending" ? "warning" : item.status === "approved" ? "success" : item.status === "rejected" ? "critical" : "neutral"
                    }
                  >
                    {titleCase(item.status)}
                  </Badge>
                  <span className="text-[10.5px] text-slate-400">{relativeTime(item.requested_at)}</span>
                </div>
              </button>
            ))
          )}
        </div>

        <div>
          <AnimatePresence mode="wait">
            {selected ? (
              <motion.div key={selected.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
                <Card>
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={RISK_TONE[selected.risk] ?? "neutral"}>{selected.risk} risk</Badge>
                        <Badge tone={selected.status === "pending" ? "warning" : selected.status === "approved" ? "success" : selected.status === "rejected" ? "critical" : "neutral"}>
                          {titleCase(selected.status)}
                        </Badge>
                        <span className="mono text-[10.5px] text-slate-400">{selected.action_key}</span>
                      </div>
                      <h3 className="mt-2 text-[16px] font-semibold text-storm-deep">{titleCase(selected.action_type)}</h3>
                      <p className="mt-0.5 break-all text-[12px] text-slate-500">{selected.target}</p>
                    </div>
                    <Link to={`/investigations/${selected.investigation_id}`}>
                      <Button variant="outline" size="sm">
                        Open investigation <ArrowRight className="h-3.5 w-3.5" />
                      </Button>
                    </Link>
                  </div>

                  <CardBody className="space-y-4">
                    <div>
                      <p className="label mb-1">Why this action</p>
                      <p className="text-[12.5px] leading-relaxed text-slate-700">{selected.reason}</p>
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="rounded-xl border border-border p-3">
                        <p className="label">Expected outcome</p>
                        <p className="mt-1 text-[11.5px] leading-relaxed text-storm">{selected.expected_outcome}</p>
                      </div>
                      <div className="rounded-xl border border-border p-3">
                        <p className="label">Side effects</p>
                        <p className="mt-1 text-[11.5px] leading-relaxed text-storm">{selected.side_effects}</p>
                      </div>
                      <div className="rounded-xl border border-border p-3">
                        <p className="label">Rollback</p>
                        <p className="mt-1 text-[11.5px] leading-relaxed text-storm">{selected.rollback}</p>
                      </div>
                      <div className="rounded-xl border border-border p-3">
                        <p className="label">Integrity</p>
                        <p className="mono mt-1 break-all text-[10.5px] text-slate-600">{selected.params_hash}</p>
                      </div>
                    </div>

                    <div>
                      <p className="label mb-1">Exact action parameters</p>
                      <pre className="mono max-h-48 overflow-auto rounded-xl border border-border bg-ice p-3 text-[10.5px] leading-relaxed text-storm">
                        {JSON.stringify(selected.params, null, 2)}
                      </pre>
                      <p className="mt-1 text-[10.5px] text-slate-400">
                        If these parameters change after you load the request, approval is refused.
                      </p>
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

                    <div className="rounded-xl bg-ice px-3 py-2">
                      <KeyValue label="Requested">{formatDate(selected.requested_at)}</KeyValue>
                      <KeyValue label="Requested by">{selected.incident_key ?? "—"}</KeyValue>
                      <KeyValue label="Decision">{selected.decided_at ? formatDate(selected.decided_at) : "Pending human review"}</KeyValue>
                      {selected.decided_by_name ? <KeyValue label="Decided by">{selected.decided_by_name}</KeyValue> : null}
                    </div>

                    {selected.decision_note ? (
                      <p className="rounded-lg border border-border bg-white px-3 py-2 text-[11.5px] italic text-slate-600">
                        “{selected.decision_note}”
                      </p>
                    ) : null}

                    {selected.status === "pending" ? (
                      selected.can_decide && has("approval:decide") ? (
                        <div className="flex flex-wrap gap-2 border-t border-border pt-3">
                          <Button size="sm" onClick={() => { setNote(""); setDialogError(null); setDialog("approve"); }}>
                            <ShieldCheck className="h-4 w-4" /> Approve
                          </Button>
                          <Button size="sm" variant="danger" onClick={() => { setNote(""); setDialogError(null); setDialog("reject"); }}>
                            <XCircle className="h-4 w-4" /> Reject
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => { setNote(""); setDialogError(null); setDialog("request_changes"); }}>
                            <RefreshCw className="h-4 w-4" /> Request changes
                          </Button>
                        </div>
                      ) : (
                        <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-800">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          <p>
                            Your role cannot decide a <strong>{selected.risk}</strong>-risk action. Approval authority is
                            determined server-side by the risk matrix in Settings.
                          </p>
                        </div>
                      )
                    ) : null}
                  </CardBody>
                </Card>
              </motion.div>
            ) : (
              <Card key="empty">
                <EmptyState
                  icon={<Inbox className="h-5 w-5" />}
                  title="Select a request"
                  description="Choose an approval request on the left to inspect its evidence and exact parameters."
                />
              </Card>
            )}
          </AnimatePresence>
        </div>
      </div>

      <Dialog
        open={dialog !== null}
        onClose={() => (busy ? undefined : setDialog(null))}
        title={dialog === "approve" ? "Approve action" : dialog === "reject" ? "Reject action" : "Request changes"}
        description={
          dialog === "approve"
            ? "Approval is bound to the exact parameter hash. Execution is verified afterwards by read-back."
            : dialog === "reject"
              ? "Rejection is final for this request and prevents all execution."
              : "The investigation replans using your modification request."
        }
      >
        <div className="space-y-3">
          <div className="rounded-lg bg-ice px-3 py-2 text-[11.5px] text-slate-600">
            <span className="font-medium text-storm">{selected ? titleCase(selected.action_type) : ""}</span>{" "}
            {selected ? `on ${selected.target}` : ""}
          </div>
          <div>
            <Label htmlFor="approval-note" hint={dialog === "reject" ? "required" : "optional"}>
              {dialog === "request_changes" ? "Requested modification" : "Decision rationale"}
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
