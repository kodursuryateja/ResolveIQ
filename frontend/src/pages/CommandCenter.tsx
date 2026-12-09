import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock3,
  FileSearch,
  FlaskConical,
  Gauge,
  Plug,
  Plus,
  ShieldCheck,
  Timer,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorNotice,
  ProgressBar,
  Skeleton,
} from "../components/ui/primitives";
import { MetricCard, ResolutionBadge, SeverityBadge, StatusBadge } from "../components/domain";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { duration, formatDate, percent, relativeTime, titleCase } from "../lib/format";
import type {
  Approval,
  EvaluationRun,
  Integration,
  InvestigationSummary,
  OverviewStats,
  Paginated,
} from "../lib/types";

const CHART_COLORS = ["#7EA5C7", "#344054", "#93B8D6", "#5E88AC", "#B8D2E8"];

export function CommandCenterPage() {
  const { has, user } = useAuth();
  const navigate = useNavigate();
  const [overview, setOverview] = useState<OverviewStats | null>(null);
  const [incidents, setIncidents] = useState<InvestigationSummary[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [evaluation, setEvaluation] = useState<EvaluationRun | null>(null);
  const [evaluationAvailable, setEvaluationAvailable] = useState(false);
  const [integrations, setIntegrations] = useState<Integration[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [ov, inv, ap] = await Promise.all([
        api<OverviewStats>("/stats/overview"),
        api<Paginated<InvestigationSummary>>("/investigations?page=1&page_size=8"),
        api<Approval[]>("/approvals?status=pending&limit=5"),
      ]);
      setOverview(ov);
      setIncidents(inv.items);
      setApprovals(ap);

      if (has("evaluation:read")) {
        const latest = await api<{ available: boolean; run_id?: string }>("/evaluations/latest");
        setEvaluationAvailable(latest.available);
        if (latest.available && latest.run_id) {
          const run = await api<EvaluationRun & { summary: Record<string, any> }>(`/evaluations/runs/${latest.run_id}`);
          setEvaluation(run);
        }
      }
      if (has("settings:read")) {
        const ints = await api<{ integrations: Integration[] }>("/integrations/status");
        setIntegrations(ints.integrations);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load the command center");
    } finally {
      setLoading(false);
    }
  }, [has]);

  useEffect(() => {
    void load();
  }, [load]);

  const severityData = Object.entries(overview?.by_severity ?? {}).map(([name, value]) => ({ name: titleCase(name), value }));
  const statusData = Object.entries(overview?.by_status ?? {})
    .map(([name, value]) => ({ name: titleCase(name), value }))
    .sort((a, b) => b.value - a.value);
  const latencyData = incidents
    .filter((i) => i.latency_ms)
    .slice(0, 7)
    .reverse()
    .map((i) => ({ name: i.incident_key.replace("INC-", ""), seconds: Number(((i.latency_ms ?? 0) / 1000).toFixed(1)) }));

  const criticalCount = overview?.by_severity?.critical ?? 0;
  const activeCount =
    (overview?.by_status?.created ?? 0) +
    (overview?.by_status?.investigating ?? 0) +
    (overview?.by_status?.planning ?? 0) +
    (overview?.by_status?.executing ?? 0) +
    (overview?.by_status?.awaiting_approval ?? 0);

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Command center"
        title={`Good ${greeting()}, ${user?.name?.split(" ")[0] ?? "operator"}`}
        description="Live operational state of every investigation, approval and integration. All figures are computed from persisted backend records."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => navigate("/evaluation")} className="hidden sm:inline-flex">
              <FlaskConical className="h-4 w-4" /> Evaluation lab
            </Button>
            {has("investigation:create") ? (
              <Button size="sm" onClick={() => navigate("/investigations/new")}>
                <Plus className="h-4 w-4" /> New investigation
              </Button>
            ) : null}
          </>
        }
      />

      {error ? <ErrorNotice message={error} onRetry={load} className="mb-4" /> : null}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard
          label="Active investigations"
          value={overview ? activeCount : "—"}
          hint={`${overview?.total ?? 0} total investigations recorded`}
          icon={<Activity className="h-4 w-4" />}
          loading={loading}
        />
        <MetricCard
          label="Critical incidents"
          value={criticalCount}
          hint="Severity classified by the interpretation agent"
          icon={<AlertTriangle className="h-4 w-4" />}
          tone={criticalCount > 0 ? "critical" : "neutral"}
          loading={loading}
        />
        <MetricCard
          label="Pending approvals"
          value={approvals.length}
          hint={approvals.length ? "Sensitive actions are paused until decided" : "No sensitive action is blocked"}
          icon={<ShieldCheck className="h-4 w-4" />}
          tone={approvals.length ? "warning" : "success"}
          loading={loading}
        />
        <MetricCard
          label="Verified resolution rate"
          value={percent(overview?.verified_resolution_rate, 0)}
          hint={
            overview?.verified_resolution_rate === null
              ? "Unavailable: no completed investigations yet"
              : `${overview?.verified_resolutions ?? 0} incidents verified resolved`
          }
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone="success"
          loading={loading}
          footer={
            overview?.verified_resolution_rate !== null && overview?.verified_resolution_rate !== undefined ? (
              <ProgressBar value={overview.verified_resolution_rate} tone="success" />
            ) : undefined
          }
        />
        <MetricCard
          label="Mean investigation time"
          value={overview?.mean_latency_ms ? duration(overview.mean_latency_ms) : "—"}
          hint="End-to-end wall clock, creation to report"
          icon={<Timer className="h-4 w-4" />}
          loading={loading}
        />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader
              title="Recent incidents"
              subtitle="Newest investigations across every status"
              icon={<FileSearch className="h-4 w-4" />}
              action={
                <Link to="/incidents" className="text-[12px] font-medium text-steel-dark hover:text-storm">
                  View all
                </Link>
              }
            />
            {loading ? (
              <div className="space-y-2 p-4">
                {[0, 1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-12 w-full" />
                ))}
              </div>
            ) : incidents.length === 0 ? (
              <EmptyState
                icon={<FileSearch className="h-5 w-5" />}
                title="No investigations yet"
                description="Submit a natural-language business request and ResolveIQ will interpret, plan, investigate and verify."
                action={
                  has("investigation:create") ? (
                    <Button size="sm" onClick={() => navigate("/investigations/new")}>
                      <Plus className="h-4 w-4" /> Launch your first investigation
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <div className="divide-y divide-border">
                {incidents.map((incident) => (
                  <Link
                    key={incident.id}
                    to={`/investigations/${incident.id}`}
                    className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-ice/70"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="mono text-[10.5px] text-slate-400">{incident.incident_key}</span>
                        <SeverityBadge severity={incident.severity} />
                        <StatusBadge status={incident.status} />
                      </div>
                      <p className="mt-1 truncate text-[13px] font-medium text-storm">{incident.title}</p>
                      <p className="mt-0.5 truncate text-[11.5px] text-slate-500">
                        {incident.affected_services?.join(", ") || "services pending"} · {relativeTime(incident.created_at)}
                      </p>
                    </div>
                    <div className="hidden shrink-0 flex-col items-end gap-1 sm:flex">
                      <ResolutionBadge status={incident.resolution_status} />
                      <span className="text-[10.5px] text-slate-400">{incident.created_by_name}</span>
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </Card>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Card>
              <CardHeader title="Workflow activity" subtitle="Investigations by current state" icon={<Gauge className="h-4 w-4" />} />
              <CardBody className="pt-2">
                {statusData.length === 0 ? (
                  <p className="py-6 text-center text-[12px] text-slate-500">No workflow activity recorded yet.</p>
                ) : (
                  <div className="space-y-2.5">
                    {statusData.map((row) => {
                      const max = Math.max(...statusData.map((s) => s.value), 1);
                      return (
                        <div key={row.name}>
                          <div className="mb-1 flex items-center justify-between text-[11.5px]">
                            <span className="text-slate-600">{row.name}</span>
                            <span className="mono text-slate-500">{row.value}</span>
                          </div>
                          <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                            <div className="h-full rounded-full bg-steel" style={{ width: `${(row.value / max) * 100}%` }} />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader title="Agent performance" subtitle="Recent end-to-end durations" icon={<Clock3 className="h-4 w-4" />} />
              <CardBody className="pt-3">
                {latencyData.length === 0 ? (
                  <p className="py-6 text-center text-[12px] text-slate-500">Latency becomes available after the first report.</p>
                ) : (
                  <div className="h-[168px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={latencyData} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke="#EDF1F6" />
                        <XAxis dataKey="name" tick={{ fontSize: 9, fill: "#64748B" }} axisLine={false} tickLine={false} />
                        <YAxis tick={{ fontSize: 9, fill: "#64748B" }} axisLine={false} tickLine={false} unit="s" />
                        <Tooltip
                          cursor={{ fill: "#F1F6FB" }}
                          contentStyle={{ fontSize: 11, borderRadius: 8, borderColor: "#E2E8F0" }}
                          formatter={(value: number) => [`${value}s`, "duration"]}
                        />
                        <Bar dataKey="seconds" radius={[4, 4, 0, 0]} fill="#7EA5C7" />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </CardBody>
            </Card>
          </div>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader
              title="Pending approvals"
              subtitle="Sensitive actions blocked on a human"
              icon={<ShieldCheck className="h-4 w-4" />}
              action={
                <Link to="/approvals" className="text-[12px] font-medium text-steel-dark hover:text-storm">
                  Open
                </Link>
              }
            />
            {loading ? (
              <div className="space-y-2 p-4">
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
              </div>
            ) : approvals.length === 0 ? (
              <div className="px-5 py-8 text-center">
                <CheckCircle2 className="mx-auto mb-2 h-6 w-6 text-success" />
                <p className="text-[12.5px] font-medium text-storm">Nothing waiting on you</p>
                <p className="mt-0.5 text-[11.5px] text-slate-500">No sensitive action is currently blocked.</p>
              </div>
            ) : (
              <div className="divide-y divide-border">
                {approvals.map((approval) => (
                  <Link key={approval.id} to="/approvals" className="block px-4 py-3 transition-colors hover:bg-ice/70">
                    <div className="flex items-center justify-between gap-2">
                      <span className="mono text-[10.5px] text-slate-400">{approval.incident_key}</span>
                      <Badge tone={approval.risk === "high" || approval.risk === "critical" ? "critical" : "warning"}>
                        {approval.risk} risk
                      </Badge>
                    </div>
                    <p className="mt-1 truncate text-[12.5px] font-medium text-storm">
                      {titleCase(approval.action_type)}
                    </p>
                    <p className="mt-0.5 truncate text-[11px] text-slate-500">{approval.target}</p>
                    <p className="mt-1 text-[10.5px] text-slate-400">{relativeTime(approval.requested_at)}</p>
                  </Link>
                ))}
              </div>
            )}
          </Card>

          <Card>
            <CardHeader title="Integration health" subtitle="Honest live/demo status" icon={<Plug className="h-4 w-4" />} />
            <CardBody className="space-y-2.5 pt-4">
              {integrations.length === 0 ? (
                <p className="text-[12px] text-slate-500">
                  {has("settings:read") ? "Run a connectivity check in Settings." : "Integration details require settings access."}
                </p>
              ) : (
                integrations.map((integration) => (
                  <div key={integration.name} className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-[12px] font-medium text-storm">{integration.label}</p>
                      <p className="mt-0.5 line-clamp-2 text-[10.5px] leading-relaxed text-slate-500">{integration.detail}</p>
                    </div>
                    <span
                      className={
                        "mt-1 h-2 w-2 shrink-0 rounded-full " +
                        (integration.status === "live"
                          ? "bg-success"
                          : integration.status === "demo"
                            ? "bg-warning"
                            : integration.status === "error"
                              ? "bg-critical"
                              : "bg-slate-300")
                      }
                      title={integration.status}
                    />
                  </div>
                ))
              )}
              {has("settings:read") ? (
                <Link to="/settings" className="inline-flex items-center gap-1 pt-1 text-[11px] font-medium text-steel-dark">
                  Connectivity checks <ArrowRight className="h-3 w-3" />
                </Link>
              ) : null}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Evaluation summary" subtitle="Measured, never fabricated" icon={<FlaskConical className="h-4 w-4" />} />
            <CardBody className="pt-4">
              {!evaluationAvailable || !evaluation ? (
                <div className="text-center">
                  <p className="text-[12.5px] font-medium text-storm">No evaluation run yet</p>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-slate-500">
                    Metrics appear only after the evaluation runner has executed real test cases.
                  </p>
                  <Link to="/evaluation">
                    <Button size="sm" variant="outline" className="mt-3">
                      Open evaluation lab
                    </Button>
                  </Link>
                </div>
              ) : (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="text-slate-600">Groundedness</span>
                    <span className="mono text-storm">{percent(evaluation.summary?.groundedness_rate ?? null, 0)}</span>
                  </div>
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="text-slate-600">Tool success</span>
                    <span className="mono text-storm">{percent(evaluation.summary?.tool_execution_success_rate ?? null, 0)}</span>
                  </div>
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="text-slate-600">Cases passed</span>
                    <span className="mono text-storm">
                      {evaluation.summary?.cases_passed ?? 0}/{evaluation.summary?.cases ?? 0}
                    </span>
                  </div>
                  <p className="pt-1 text-[10.5px] text-slate-400">
                    Run {formatDate(evaluation.started_at)} · mode {evaluation.mode}
                  </p>
                  <Link to="/evaluation" className="inline-flex items-center gap-1 text-[11px] font-medium text-steel-dark">
                    Inspect results <ArrowRight className="h-3 w-3" />
                  </Link>
                </div>
              )}
            </CardBody>
          </Card>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Severity distribution" subtitle="Classified by the interpretation agent" icon={<AlertTriangle className="h-4 w-4" />} />
          <CardBody>
            {severityData.length === 0 ? (
              <p className="py-8 text-center text-[12px] text-slate-500">Severity data appears after the first investigation.</p>
            ) : (
              <div className="h-[190px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={severityData} margin={{ top: 4, right: 8, left: -22, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke="#EDF1F6" />
                    <XAxis dataKey="name" tick={{ fontSize: 10, fill: "#64748B" }} axisLine={false} tickLine={false} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#64748B" }} axisLine={false} tickLine={false} />
                    <Tooltip cursor={{ fill: "#F1F6FB" }} contentStyle={{ fontSize: 11, borderRadius: 8, borderColor: "#E2E8F0" }} />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                      {severityData.map((_, index) => (
                        <Cell key={index} fill={CHART_COLORS[index % CHART_COLORS.length]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="ResolveIQ guarantees" subtitle="What the system will and will not do" icon={<ShieldCheck className="h-4 w-4" />} />
          <CardBody className="grid gap-2.5 sm:grid-cols-2">
            {[
              ["Verified, not assumed", "Claims are checked against retrieved documents and tool output."],
              ["Approval is enforced", "Server-side RBAC and parameter hashing block unauthorised execution."],
              ["Failures are visible", "Timeouts degrade gracefully and are recorded in the timeline."],
              ["Demo data is labelled", "Fictional adapters are marked everywhere they appear."],
            ].map(([title, body]) => (
              <div key={title} className="rounded-lg border border-border bg-ice px-3 py-2.5">
                <p className="text-[11.5px] font-semibold text-storm">{title}</p>
                <p className="mt-0.5 text-[11px] leading-relaxed text-slate-500">{body}</p>
              </div>
            ))}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function greeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "morning";
  if (hour < 18) return "afternoon";
  return "evening";
}
