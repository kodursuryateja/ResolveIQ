import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Filter,
  History,
  Plus,
  Search,
  SearchX,
  SlidersHorizontal,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  ErrorNotice,
  Input,
  Select,
  Skeleton,
} from "../components/ui/primitives";
import { LifecycleBadge, ResolutionBadge, SeverityBadge, StatusBadge } from "../components/domain";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { cn, duration, formatDate, percent, relativeTime } from "../lib/format";
import type { InvestigationSummary, OverviewStats, Paginated } from "../lib/types";

const STATUSES = [
  "created",
  "planning",
  "investigating",
  "awaiting_approval",
  "awaiting_clarification",
  "executing",
  "completed",
  "partially_completed",
  "rejected",
  "failed",
  "cancelled",
];

const PAGE_SIZE = 15;

export function IncidentHistoryPage() {
  const navigate = useNavigate();
  const { has, user } = useAuth();
  const [items, setItems] = useState<InvestigationSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [status, setStatus] = useState("");
  const [severity, setSeverity] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [overview, setOverview] = useState<OverviewStats | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebounced(query.trim());
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
      if (debounced) params.set("q", debounced);
      if (status) params.set("status", status);
      if (severity) params.set("severity", severity);
      const [list, stats] = await Promise.all([
        api<Paginated<InvestigationSummary>>(`/investigations?${params.toString()}`),
        api<OverviewStats>("/stats/overview"),
      ]);
      setItems(list.items);
      setTotal(list.total);
      setOverview(stats);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load incident history");
    } finally {
      setLoading(false);
    }
  }, [page, debounced, status, severity]);

  useEffect(() => {
    void load();
  }, [load]);

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filtersActive = Boolean(debounced || status || severity);

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow={user?.role === "customer" ? "My requests" : user?.role === "vendor" ? "Assigned work" : "Request queue"}
        title={
          user?.role === "customer" ? "My service requests" : user?.role === "vendor" ? "Requests assigned to your vendor" : "Service request register"
        }
        description={
          user?.role === "customer"
            ? "Only the requests you raised are listed. Open one to follow its lifecycle, read the report and respond to questions."
            : user?.role === "vendor"
              ? "Only requests explicitly assigned to your vendor account are returned — unassigned work and other vendors' jobs never appear."
              : "Every request, its lifecycle state and the distinction between what was recommended, executed and independently verified."
        }
        actions={
          has("investigation:create") ? (
            <Button size="sm" onClick={() => navigate("/investigations/new")}>
              <Plus className="h-4 w-4" /> New request
            </Button>
          ) : undefined
        }
      />

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          ["Total investigations", overview?.total ?? 0],
          ["Verified resolved", overview?.verified_resolutions ?? 0],
          ["Verified rate", percent(overview?.verified_resolution_rate, 0)],
          ["Mean resolution time", overview?.mean_latency_ms ? duration(overview.mean_latency_ms) : "—"],
        ].map(([label, value]) => (
          <Card key={String(label)} className="p-4">
            <p className="label">{label}</p>
            <p className="mt-1 text-xl font-semibold text-storm-deep">{value}</p>
          </Card>
        ))}
      </div>

      <Card>
        <div className="flex flex-col gap-3 border-b border-border px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="relative max-w-md flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by incident key, title or request…"
              className="pl-9"
              aria-label="Search investigations"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500">
              <SlidersHorizontal className="h-3.5 w-3.5" /> Filters
            </span>
            <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="h-9 w-[168px] text-[12px]">
              <option value="">All statuses</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>{s.replace(/_/g, " ")}</option>
              ))}
            </Select>
            <Select value={severity} onChange={(e) => { setSeverity(e.target.value); setPage(1); }} className="h-9 w-[140px] text-[12px]">
              <option value="">All severities</option>
              {["critical", "high", "medium", "low", "unknown"].map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </Select>
            {filtersActive ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setQuery("");
                  setStatus("");
                  setSeverity("");
                  setPage(1);
                }}
              >
                Clear
              </Button>
            ) : null}
          </div>
        </div>

        {error ? (
          <div className="p-4">
            <ErrorNotice message={error} onRetry={load} />
          </div>
        ) : loading ? (
          <div className="space-y-2 p-4">
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <Skeleton key={i} className="h-14 w-full" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={filtersActive ? <SearchX className="h-5 w-5" /> : <History className="h-5 w-5" />}
            title={filtersActive ? "No matching investigations" : "No investigations yet"}
            description={
              filtersActive
                ? "Try a broader search or clear the filters."
                : "Launch an investigation and it will appear in this archive with its full audit trail."
            }
            action={
              has("investigation:create") && !filtersActive ? (
                <Button size="sm" onClick={() => navigate("/investigations/new")}>
                  <Plus className="h-4 w-4" /> Start an investigation
                </Button>
              ) : undefined
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1120px] text-left">
              <thead>
                <tr className="border-b border-border bg-ice/60 text-[10.5px] uppercase tracking-wide text-slate-500">
                  <th className="px-4 py-2.5 font-semibold">Incident</th>
                  <th className="px-4 py-2.5 font-semibold">Request</th>
                  <th className="px-4 py-2.5 font-semibold">Lifecycle</th>
                  <th className="px-4 py-2.5 font-semibold">Workflow</th>
                  <th className="px-4 py-2.5 font-semibold">Severity</th>
                  <th className="px-4 py-2.5 font-semibold">Resolution</th>
                  <th className="px-4 py-2.5 font-semibold">Duration</th>
                  <th className="px-4 py-2.5 font-semibold">Opened</th>
                  <th className="px-4 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((incident) => (
                  <tr
                    key={incident.id}
                    onClick={() => navigate(`/investigations/${incident.id}`)}
                    className="cursor-pointer transition-colors hover:bg-ice/60"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") navigate(`/investigations/${incident.id}`);
                    }}
                  >
                    <td className="whitespace-nowrap px-4 py-3">
                      <span className="mono text-[11px] text-storm">{incident.incident_key}</span>
                      <p className="mt-0.5 text-[10.5px] text-slate-400">{incident.created_by_name}</p>
                    </td>
                    <td className="max-w-[320px] px-4 py-3">
                      <p className="truncate text-[12.5px] font-medium text-storm">{incident.title}</p>
                      <p className="mt-0.5 truncate text-[11px] text-slate-500">
                        {incident.affected_services?.join(", ") || "services pending"}
                      </p>
                      <p className="mt-0.5 truncate text-[10.5px] text-slate-400">
                        {incident.assigned_to_name ?? incident.assigned_vendor_name ?? "Unassigned"} · {incident.priority} priority
                      </p>
                    </td>
                    <td className="px-4 py-3"><LifecycleBadge status={incident.lifecycle_status} /></td>
                    <td className="px-4 py-3"><StatusBadge status={incident.status} /></td>
                    <td className="px-4 py-3"><SeverityBadge severity={incident.severity} /></td>
                    <td className="px-4 py-3"><ResolutionBadge status={incident.resolution_status} /></td>
                    <td className="whitespace-nowrap px-4 py-3 text-[11.5px] text-slate-600">{duration(incident.latency_ms)}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-[11.5px] text-slate-500">
                      <span title={formatDate(incident.created_at)}>{relativeTime(incident.created_at)}</span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <ArrowRight className="ml-auto h-4 w-4 text-slate-300" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {total > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-3">
            <p className="text-[11.5px] text-slate-500">
              Showing {(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, total)} of {total}
              {debounced ? ` for “${debounced}”` : ""}
            </p>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                <ChevronLeft className="h-3.5 w-3.5" /> Previous
              </Button>
              <span className="mono text-[11px] text-slate-500">
                {page} / {pages}
              </span>
              <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => setPage((p) => Math.min(pages, p + 1))}>
                Next <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
