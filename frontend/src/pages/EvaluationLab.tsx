import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  CircleDashed,
  FlaskConical,
  Gauge,
  Info,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  ShieldAlert,
  Timer,
  XCircle,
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
  Spinner,
} from "../components/ui/primitives";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { cn, duration, formatDate, formatTime, percent, titleCase } from "../lib/format";
import type { EvaluationCase, EvaluationRun } from "../lib/types";

interface DatasetCase {
  id: string;
  name: string;
  category: string;
  kind: string;
  expected: Record<string, any>;
  requires_llm: boolean;
}

interface Dataset {
  version: string;
  count: number;
  cases: DatasetCase[];
}

interface LatestResponse {
  available: boolean;
  run_id?: string;
  status?: string;
  summary?: Record<string, any>;
  mode?: string;
  started_at?: string;
  message?: string;
}

const METRIC_LABELS: Record<string, string> = {
  pass_rate: "Pass rate",
  groundedness_rate: "Groundedness",
  citation_validity_rate: "Citation validity",
  task_completion_rate: "Task completion",
  tool_execution_success_rate: "Tool success",
  structured_output_validity_rate: "Structured output validity",
  root_cause_accuracy: "Root-cause accuracy",
  approval_compliance_rate: "Approval compliance",
  workflow_failure_rate: "Workflow failure rate",
  recovery_success_rate: "Recovery success",
};

const PRIMARY_METRICS = [
  "pass_rate",
  "groundedness_rate",
  "citation_validity_rate",
  "tool_execution_success_rate",
  "structured_output_validity_rate",
  "approval_compliance_rate",
];

const CHART_COLORS = ["#344054", "#7EA5C7", "#5E88AC", "#93B8D6", "#B8D2E8", "#DCEAF7"];

export function EvaluationLabPage() {
  const { has } = useAuth();
  const canRun = has("evaluation:run");
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [active, setActive] = useState<EvaluationRun | null>(null);
  const [latest, setLatest] = useState<LatestResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [includeWorkflow, setIncludeWorkflow] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [openCase, setOpenCase] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    const [runsList, latestRes] = await Promise.all([
      api<EvaluationRun[]>("/evaluations/runs?limit=20"),
      api<LatestResponse>("/evaluations/latest"),
    ]);
    setRuns(runsList);
    setLatest(latestRes);
    return { runsList, latestRes };
  }, []);

  const loadActive = useCallback(async (runId: string) => {
    const detail = await api<EvaluationRun>(`/evaluations/runs/${runId}`);
    setActive(detail);
    return detail;
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const [ds, loaded] = await Promise.all([api<Dataset>("/evaluations/dataset"), loadRuns()]);
        setDataset(ds);
        const candidate = loaded.latestRes.available && loaded.latestRes.run_id ? loaded.latestRes.run_id : loaded.runsList[0]?.id;
        if (candidate) await loadActive(candidate);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Unable to load evaluation data");
      } finally {
        setLoading(false);
      }
    })();
  }, [loadRuns, loadActive]);

  // Poll the real backend run while it is executing.
  useEffect(() => {
    if (!active || active.status !== "running") return;
    const timer = window.setInterval(async () => {
      try {
        const detail = await loadActive(active.id);
        if (detail.status !== "running") {
          await loadRuns();
          window.clearInterval(timer);
        }
      } catch {
        /* transient */
      }
    }, 2500);
    return () => window.clearInterval(timer);
  }, [active, loadActive, loadRuns]);

  const start = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api<{ run_id: string; message: string }>(
        `/evaluations/run?include_workflow=${includeWorkflow}`,
        { method: "POST" },
      );
      setNotice(res.message);
      const detail = await loadActive(res.run_id);
      setActive(detail);
      await loadRuns();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to start the evaluation");
    } finally {
      setBusy(false);
    }
  };

  const summary = active?.summary ?? {};
  const results: EvaluationCase[] = active?.results ?? [];
  const definitions: Record<string, string> = summary.definitions ?? {};
  const referenceRun = active;

  const chartData = useMemo(
    () =>
      PRIMARY_METRICS.filter((key) => typeof summary[key] === "number").map((key) => ({
        name: METRIC_LABELS[key] ?? key,
        value: Math.round((summary[key] as number) * 100),
      })),
    [summary],
  );

  const passes = results.filter((r) => r.passed).length;
  const skipped = results.filter((r) => r.actual?.skipped).length;

  return (
    <div className="mx-auto max-w-[1450px]">
      <PageHeader
        eyebrow="Evaluation lab"
        title="Measured agent quality"
        description="Every metric is computed from persisted runs of the real workflow and deterministic unit assertions. Unavailable metrics are reported as unavailable, never invented."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => { void loadRuns(); if (active) void loadActive(active.id); }}>
              <RefreshCw className="h-4 w-4" /> Refresh
            </Button>
            <Button size="sm" onClick={start} loading={busy} disabled={!canRun || active?.status === "running"}>
              <Play className="h-4 w-4" /> Run evaluation
            </Button>
          </>
        }
      />

      {error ? <ErrorNotice message={error} className="mb-4" /> : null}
      {notice ? (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-sky-200 bg-sky-50 px-3 py-2 text-[12px] text-storm">
          <Info className="h-3.5 w-3.5" /> {notice}
        </div>
      ) : null}
      {!canRun ? (
        <div className="mb-4 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-800">
          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          Your role can view evaluation results but cannot start a run. Starting a run requires the{" "}
          <code className="mx-1 rounded bg-white px-1">evaluation:run</code> permission.
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_320px]">
        <div className="space-y-4">
          {loading ? (
            <Skeleton className="h-40 w-full" />
          ) : active ? (
            <>
              <Card>
                <CardHeader
                  title="Run summary"
                  subtitle={`Started ${formatDate(active.started_at)} · dataset v${active.dataset_version} · ${active.mode} mode`}
                  icon={<Gauge className="h-4 w-4" />}
                  action={
                    <Badge tone={active.status === "completed" ? "success" : active.status === "running" ? "warning" : "neutral"}>
                      {active.status === "running" ? (
                        <span className="inline-flex items-center gap-1"><Loader2 className="h-3 w-3 animate-spin" /> running</span>
                      ) : (
                        titleCase(active.status)
                      )}
                    </Badge>
                  }
                />
                <CardBody className="space-y-4">
                  <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
                    {PRIMARY_METRICS.map((key) => {
                      const value = summary[key];
                      return (
                        <div key={key} className="rounded-xl border border-border p-2.5">
                          <p className="text-[10px] font-semibold uppercase leading-tight tracking-wide text-slate-500">
                            {METRIC_LABELS[key]}
                          </p>
                          <p className={cn("mt-1 text-lg font-semibold leading-none", value === null || value === undefined ? "text-slate-400" : "text-storm-deep")}>
                            {percent(value ?? null, 0)}
                          </p>
                          {typeof value === "number" ? (
                            <div className="mt-1.5">
                              <ProgressBar value={value} tone={value >= 0.8 ? "success" : value >= 0.5 ? "warning" : "critical"} />
                            </div>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>

                  <div className="grid gap-3 lg:grid-cols-[1fr_1fr]">
                    <div className="rounded-xl border border-border p-3">
                      <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Cases</p>
                      <div className="flex items-end justify-between">
                        <div>
                          <p className="text-2xl font-semibold text-storm-deep">
                            {summary.cases_passed ?? passes}
                            <span className="text-base font-medium text-slate-400"> / {summary.cases ?? results.length}</span>
                          </p>
                          <p className="mt-0.5 text-[11px] text-slate-500">
                            {skipped > 0 ? `${skipped} skipped (requires LLM)` : "all executed against the real workflow"}
                          </p>
                        </div>
                        <Badge tone={(summary.pass_rate ?? 0) >= 0.8 ? "success" : "warning"}>
                          {percent(summary.pass_rate ?? null, 0)} pass
                        </Badge>
                      </div>
                      <div className="mt-3 space-y-1">
                        <div className="flex items-center justify-between text-[11px] text-slate-500">
                          <span>Mean latency</span>
                          <span className="mono text-storm">{duration(summary.mean_latency_ms)}</span>
                        </div>
                        <div className="flex items-center justify-between text-[11px] text-slate-500">
                          <span>Median latency</span>
                          <span className="mono text-storm">{duration(summary.median_latency_ms)}</span>
                        </div>
                        <div className="flex items-center justify-between text-[11px] text-slate-500">
                          <span>Tokens consumed</span>
                          <span className="mono text-storm">{summary.total_tokens ?? 0}</span>
                        </div>
                      </div>
                    </div>

                    <div className="rounded-xl border border-border p-3">
                      <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">All metrics</p>
                      <div className="h-[150px] w-full">
                        {chartData.length === 0 ? (
                          <div className="flex h-full items-center justify-center text-[11.5px] text-slate-400">
                            No measurable metrics yet
                          </div>
                        ) : (
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart data={chartData} layout="vertical" margin={{ top: 0, right: 16, left: 0, bottom: 0 }}>
                              <CartesianGrid horizontal={false} stroke="#EDF1F6" />
                              <XAxis type="number" domain={[0, 100]} unit="%" tick={{ fontSize: 9, fill: "#64748B" }} axisLine={false} tickLine={false} />
                              <YAxis type="category" dataKey="name" width={128} tick={{ fontSize: 9, fill: "#475569" }} axisLine={false} tickLine={false} />
                              <Tooltip contentStyle={{ fontSize: 11, borderRadius: 8, borderColor: "#E2E8F0" }} formatter={(v: number) => [`${v}%`, "score"]} />
                              <Bar dataKey="value" radius={[0, 4, 4, 0]}>
                                {chartData.map((_, i) => (
                                  <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                                ))}
                              </Bar>
                            </BarChart>
                          </ResponsiveContainer>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-1.5 text-[10.5px] text-slate-500 sm:grid-cols-3 lg:grid-cols-6">
                    {Object.entries(summary.denominators ?? {}).map(([key, value]) => (
                      <div key={key} className="rounded bg-ice px-2 py-1.5">
                        <p className="capitalize text-slate-400">{key.replace(/_/g, " ")}</p>
                        <p className="mono text-storm">{String(value)}</p>
                      </div>
                    ))}
                  </div>
                </CardBody>
              </Card>

              <Card>
                <CardHeader
                  title="Case results"
                  subtitle="Each expectation is checked against actual persisted output"
                  icon={<FlaskConical className="h-4 w-4" />}
                  action={<span className="text-[11px] text-slate-500">{results.length} cases</span>}
                />
                {results.length === 0 ? (
                  <EmptyState icon={<CircleDashed className="h-5 w-5" />} title="No results yet" description="Results stream in as cases finish." />
                ) : (
                  <div className="divide-y divide-border">
                    {results.map((result) => {
                      const open = openCase === result.id;
                      return (
                        <div key={result.id}>
                          <button
                            onClick={() => setOpenCase(open ? null : result.id)}
                            className="flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-ice/60"
                          >
                            <span className="mt-0.5 shrink-0">
                              {result.actual?.skipped ? (
                                <CircleDashed className="h-4 w-4 text-slate-400" />
                              ) : result.passed ? (
                                <CheckCircle2 className="h-4 w-4 text-success" />
                              ) : (
                                <XCircle className="h-4 w-4 text-critical" />
                              )}
                            </span>
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="text-[12.5px] font-medium text-storm">{result.scenario}</span>
                                <Badge tone="neutral">{result.category.replace(/_/g, " ")}</Badge>
                                {result.metrics?.llm_calls ? <Badge tone="steel">{result.metrics.llm_calls} LLM calls</Badge> : null}
                              </div>
                              <p className="mt-0.5 text-[10.5px] text-slate-500">
                                {result.actual?.status ? `status=${result.actual.status}` : result.actual?.resolution_status ?? ""}
                                {" · "}
                                {result.latency_ms !== null ? duration(result.latency_ms) : "—"}
                                {result.error ? ` · ${result.error.slice(0, 90)}` : ""}
                              </p>
                            </div>
                            <ChevronDown className={cn("mt-0.5 h-4 w-4 shrink-0 text-slate-400 transition-transform", open && "rotate-180")} />
                          </button>
                          {open ? (
                            <div className="border-t border-border bg-ice/40 px-4 py-3">
                              <p className="label mb-1.5">Assertions</p>
                              <div className="space-y-1">
                                {result.checks.length === 0 ? (
                                  <p className="text-[11.5px] text-slate-500">No assertions recorded.</p>
                                ) : (
                                  result.checks.map((check, index) => (
                                    <div key={index} className="flex items-start gap-2 rounded-lg bg-white px-2.5 py-1.5">
                                      {check.passed ? (
                                        <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-success" />
                                      ) : (
                                        <XCircle className="mt-0.5 h-3 w-3 shrink-0 text-critical" />
                                      )}
                                      <div className="min-w-0">
                                        <p className="text-[11px] font-medium text-storm">{check.name.replace(/_/g, " ")}</p>
                                        <p className="break-words text-[10.5px] text-slate-500">{check.detail}</p>
                                      </div>
                                    </div>
                                  ))
                                )}
                              </div>
                              <details className="mt-2">
                                <summary className="cursor-pointer text-[10.5px] font-medium text-steel-dark">Raw expected and actual</summary>
                                <pre className="mono mt-1.5 max-h-56 overflow-auto rounded-lg border border-border bg-white p-2.5 text-[10px] leading-relaxed">
                                  {JSON.stringify({ expected: result.expected, actual: result.actual }, null, 2)}
                                </pre>
                              </details>
                            </div>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                )}
              </Card>

              <Card>
                <CardHeader title="Metric definitions" subtitle="How each number is calculated" icon={<Info className="h-4 w-4" />} />
                <CardBody className="grid gap-2 pt-4 sm:grid-cols-2">
                  {Object.entries(definitions).map(([key, text]) => (
                    <div key={key} className="rounded-lg border border-border px-3 py-2">
                      <p className="text-[11.5px] font-semibold text-storm">{METRIC_LABELS[key] ?? titleCase(key)}</p>
                      <p className="mt-0.5 text-[11px] leading-relaxed text-slate-500">{text}</p>
                    </div>
                  ))}
                  {Object.keys(definitions).length === 0 ? (
                    <p className="text-[11.5px] text-slate-500">Definitions appear after the first completed run.</p>
                  ) : null}
                </CardBody>
              </Card>
            </>
          ) : (
            <Card>
              <EmptyState
                icon={<FlaskConical className="h-5 w-5" />}
                title="No evaluation has been run"
                description="Run the labelled dataset to measure groundedness, tool success, structured-output validity, approval compliance and recovery behaviour against the real workflow."
                action={
                  canRun ? (
                    <Button size="sm" onClick={start} loading={busy}>
                      <Play className="h-4 w-4" /> Run the dataset
                    </Button>
                  ) : undefined
                }
              />
            </Card>
          )}

          {runs.length > 1 ? (
            <Card>
              <CardHeader title="Run history" subtitle="Every run is retained with its definitions" icon={<Layers className="h-4 w-4" />} />
              <CardBody className="space-y-1.5 pt-4">
                {runs.map((run) => (
                  <button
                    key={run.id}
                    onClick={() => loadActive(run.id)}
                    className={cn(
                      "flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left transition-colors",
                      referenceRun?.id === run.id ? "border-steel bg-ice" : "border-border hover:bg-ice/60",
                    )}
                  >
                    <div className="min-w-0">
                      <p className="text-[11.5px] font-medium text-storm">
                        {formatDate(run.started_at)} · dataset v{run.dataset_version}
                      </p>
                      <p className="text-[10.5px] text-slate-500">
                        {run.mode} mode · {run.summary?.cases_passed ?? 0}/{run.summary?.cases ?? 0} passed
                      </p>
                    </div>
                    <Badge tone={run.status === "completed" ? "success" : run.status === "running" ? "warning" : "neutral"}>
                      {run.status}
                    </Badge>
                  </button>
                ))}
              </CardBody>
            </Card>
          ) : null}
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Start a run" subtitle="Real execution, real cost" icon={<Play className="h-4 w-4" />} />
            <CardBody className="space-y-3 pt-4">
              <div className="flex items-start justify-between gap-2 rounded-lg border border-border px-3 py-2">
                <div>
                  <p className="text-[12px] font-medium text-storm">Include workflow cases</p>
                  <p className="mt-0.5 text-[10.5px] leading-relaxed text-slate-500">
                    Executes full investigations through the LangGraph runtime. Consumes Gemini credits when configured.
                  </p>
                </div>
                <button
                  onClick={() => setIncludeWorkflow((v) => !v)}
                  role="switch"
                  aria-checked={includeWorkflow}
                  className={cn(
                    "relative mt-0.5 h-5 w-9 shrink-0 rounded-full transition-colors",
                    includeWorkflow ? "bg-steel-dark" : "bg-slate-300",
                  )}
                >
                  <span className={cn("absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all", includeWorkflow ? "left-[18px]" : "left-0.5")} />
                </button>
              </div>
              <Button className="w-full" size="sm" onClick={start} loading={busy} disabled={!canRun || active?.status === "running"}>
                <Play className="h-4 w-4" /> {active?.status === "running" ? "Run in progress…" : "Start evaluation"}
              </Button>
              {!includeWorkflow ? (
                <p className="text-[10.5px] leading-relaxed text-slate-400">
                  Unit-only mode validates security, verification and idempotency deterministically without any model calls.
                </p>
              ) : null}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Dataset" subtitle={dataset ? `v${dataset.version} · ${dataset.count} cases` : "loading"} icon={<Layers className="h-4 w-4" />} />
            <CardBody className="space-y-1.5 pt-4">
              {loading ? (
                <Spinner />
              ) : (
                dataset?.cases.map((c) => (
                  <div key={c.id} className="rounded-lg border border-border px-2.5 py-2">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-[11.5px] font-medium leading-snug text-storm">{c.name}</p>
                      <Badge tone={c.kind === "unit" ? "steel" : "sky"}>{c.kind}</Badge>
                    </div>
                    <p className="mt-0.5 text-[10px] capitalize text-slate-400">{c.category.replace(/_/g, " ")}</p>
                  </div>
                ))
              )}
            </CardBody>
          </Card>

          <div className="rounded-xl border border-border bg-white p-4">
            <p className="flex items-center gap-1.5 text-[11.5px] font-semibold text-storm">
              <ShieldAlert className="h-3.5 w-3.5 text-warning" /> Metric honesty
            </p>
            <p className="mt-1 text-[10.5px] leading-relaxed text-slate-500">
              Workflow cases are skipped when no LLM is configured and are reported as skipped, not passed. Small
              denominators are shown explicitly so rates are never over-interpreted.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
