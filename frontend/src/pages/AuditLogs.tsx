import { useCallback, useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  Filter,
  ScrollText,
  Search,
  ShieldCheck,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Input,
  Select,
  Skeleton,
} from "../components/ui/primitives";
import { api, ApiError } from "../lib/api";
import { cn, formatDate } from "../lib/format";
import type { AuditEntry } from "../lib/types";

const PAGE_SIZE = 50;

const OUTCOME_TONE: Record<string, "success" | "warning" | "critical" | "neutral"> = {
  ok: "success",
  success: "success",
  denied: "critical",
  error: "critical",
  failure: "critical",
  skipped: "neutral",
};

export function AuditLogsPage() {
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [actions, setActions] = useState<string[]>([]);
  const [action, setAction] = useState("");
  const [actor, setActor] = useState("");
  const [outcome, setOutcome] = useState("");
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebounced(query.trim());
      setOffset(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
      if (action) params.set("action", action);
      if (actor) params.set("actor", actor);
      if (outcome) params.set("outcome", outcome);
      if (debounced) params.set("q", debounced);
      const [rows, meta] = await Promise.all([
        api<AuditEntry[]>(`/audit?${params.toString()}`),
        api<{ actions: string[] }>("/audit/actions"),
      ]);
      setEntries(rows);
      setActions(meta.actions);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load audit logs");
    } finally {
      setLoading(false);
    }
  }, [offset, action, actor, outcome, debounced]);

  useEffect(() => {
    void load();
  }, [load]);

  const reset = () => {
    setAction("");
    setActor("");
    setOutcome("");
    setQuery("");
    setOffset(0);
  };

  const exportCsv = () => {
    const header = ["timestamp", "actor", "role", "action", "resource_type", "resource_id", "outcome", "detail", "ip"];
    const escape = (value: unknown) => `"${String(value ?? "").replace(/"/g, '""')}"`;
    const rows = entries.map((entry) =>
      [entry.ts, entry.actor, entry.actor_role, entry.action, entry.resource_type, entry.resource_id, entry.outcome, entry.detail, entry.ip]
        .map(escape)
        .join(","),
    );
    const blob = new Blob([[header.join(","), ...rows].join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `resolveiq-audit-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto max-w-[1450px]">
      <PageHeader
        eyebrow="Audit logs"
        title="Immutable operational record"
        description="Security-relevant events are recorded server-side with actor, role, outcome and a redacted detail string. Secrets are removed before persistence."
        actions={
          <Button variant="outline" size="sm" onClick={exportCsv} disabled={entries.length === 0}>
            <Download className="h-4 w-4" /> Export page (CSV)
          </Button>
        }
      />

      {error ? <ErrorNotice message={error} onRetry={load} className="mb-4" /> : null}

      <Card>
        <div className="flex flex-col gap-2 border-b border-border px-4 py-3 lg:flex-row lg:items-center">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search detail, resource or action…"
              className="pl-9"
              aria-label="Search audit logs"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500">
              <Filter className="h-3.5 w-3.5" />
            </span>
            <Select value={action} onChange={(e) => { setAction(e.target.value); setOffset(0); }} className="h-9 w-[170px] text-[12px]">
              <option value="">All actions</option>
              {actions.map((a) => (
                <option key={a} value={a}>{a}</option>
              ))}
            </Select>
            <Select value={outcome} onChange={(e) => { setOutcome(e.target.value); setOffset(0); }} className="h-9 w-[130px] text-[12px]">
              <option value="">All outcomes</option>
              {["ok", "denied", "error", "skipped"].map((o) => (
                <option key={o} value={o}>{o}</option>
              ))}
            </Select>
            <Input
              value={actor}
              onChange={(e) => { setActor(e.target.value); setOffset(0); }}
              placeholder="actor email"
              className="h-9 w-[180px] text-[12px]"
              aria-label="Filter by actor"
            />
            <Button variant="ghost" size="sm" onClick={reset}>
              Reset
            </Button>
          </div>
        </div>

        {loading ? (
          <div className="space-y-2 p-4">
            {[0, 1, 2, 3, 4, 5, 6].map((i) => (
              <Skeleton key={i} className="h-11 w-full" />
            ))}
          </div>
        ) : entries.length === 0 ? (
          <EmptyState
            icon={<ScrollText className="h-5 w-5" />}
            title="No audit entries match"
            description="Adjust the filters, or perform an action to generate a new logged event."
          />
        ) : (
          <div className="divide-y divide-border">
            {entries.map((entry) => {
              const expanded = open === entry.id;
              return (
                <div key={entry.id}>
                  <button
                    onClick={() => setOpen(expanded ? null : entry.id)}
                    className="flex w-full items-start gap-3 px-4 py-2.5 text-left transition-colors hover:bg-ice/60"
                  >
                    <span className="mono mt-0.5 w-[132px] shrink-0 text-[10.5px] text-slate-400">{formatDate(entry.ts)}</span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="mono text-[11.5px] font-medium text-storm">{entry.action}</span>
                        <Badge tone={OUTCOME_TONE[entry.outcome] ?? "neutral"}>{entry.outcome}</Badge>
                        <span className="text-[10.5px] text-slate-500">{entry.actor}</span>
                        <Badge tone="neutral">{entry.actor_role}</Badge>
                      </div>
                      <p className="mt-0.5 line-clamp-1 text-[11px] text-slate-500">{entry.detail}</p>
                    </div>
                    <div className="hidden shrink-0 items-center gap-2 text-[10.5px] text-slate-400 sm:flex">
                      <span className="mono">{entry.resource_type}</span>
                      <span className="mono max-w-[110px] truncate">{entry.resource_id}</span>
                      <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", expanded && "rotate-180")} />
                    </div>
                  </button>
                  {expanded ? (
                    <div className="border-t border-border bg-ice/40 px-4 py-3">
                      <div className="grid gap-2 text-[11.5px] sm:grid-cols-2">
                        <div><span className="text-slate-500">Actor:</span> <span className="text-storm">{entry.actor}</span> ({entry.actor_role})</div>
                        <div><span className="text-slate-500">Outcome:</span> <span className="text-storm">{entry.outcome}</span></div>
                        <div><span className="text-slate-500">Resource:</span> <span className="mono text-[10.5px] text-storm">{entry.resource_type}/{entry.resource_id}</span></div>
                        <div><span className="text-slate-500">IP:</span> <span className="mono text-[10.5px] text-storm">{entry.ip ?? "—"}</span></div>
                        <div className="sm:col-span-2"><span className="text-slate-500">Timestamp:</span> <span className="text-storm">{new Date(entry.ts).toISOString()}</span></div>
                      </div>
                      <p className="mt-2 whitespace-pre-wrap break-words text-[11.5px] leading-relaxed text-slate-700">{entry.detail}</p>
                      {Object.keys(entry.meta ?? {}).length > 0 ? (
                        <pre className="mono mt-2 max-h-52 overflow-auto rounded-lg border border-border bg-white p-2.5 text-[10px] leading-relaxed">
                          {JSON.stringify(entry.meta, null, 2)}
                        </pre>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-3">
          <p className="inline-flex items-center gap-1.5 text-[11px] text-slate-500">
            <ShieldCheck className="h-3.5 w-3.5 text-success" />
            {entries.length} entries on this page · newest first
          </p>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}>
              <ChevronLeft className="h-3.5 w-3.5" /> Previous
            </Button>
            <Button variant="outline" size="sm" disabled={entries.length < PAGE_SIZE} onClick={() => setOffset((o) => o + PAGE_SIZE)}>
              Next <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </Card>
    </div>
  );
}
