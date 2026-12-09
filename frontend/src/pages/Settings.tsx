import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Cpu,
  Database,
  Github,
  Globe,
  KeyRound,
  Layers,
  Lock,
  LogOut,
  Plug,
  RefreshCw,
  Server,
  Settings2,
  ShieldCheck,
  Sparkles,
  Terminal,
  Timer,
  UserCheck,
  Users,
  XCircle,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorNotice,
  ProgressBar,
  Skeleton,
  Spinner,
} from "../components/ui/primitives";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { cn, duration, formatDate } from "../lib/format";
import { roleLabel } from "../components/domain";
import type { Integration, SettingsView } from "../lib/types";

interface Health {
  status: string;
  version: string;
  database: string;
  llm_configured: boolean;
  knowledge_backend: string;
  active_workflows: number;
}

interface Readiness {
  ready: boolean;
  checks: Record<string, string>;
}

interface ToolSpec {
  name: string;
  description: string;
  permission: string;
  risk: string;
  requires_approval: boolean;
  timeout_seconds: number;
  max_retries: number;
  side_effects: string;
  tags: string[];
}

const STATUS_TONE: Record<string, "success" | "warning" | "critical" | "neutral"> = {
  live: "success",
  demo: "warning",
  not_configured: "neutral",
  not_checked: "neutral",
  error: "critical",
};

const STATUS_LABEL: Record<string, string> = {
  live: "Live",
  demo: "Demo adapter",
  not_configured: "Not configured",
  not_checked: "Not checked",
  error: "Error",
};

export function SettingsPage() {
  const { user, logout, has } = useAuth();
  const navigate = useNavigate();
  const [settings, setSettings] = useState<SettingsView | null>(null);
  const [integrations, setIntegrations] = useState<Integration[]>([]);
  const [tools, setTools] = useState<ToolSpec[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [loading, setLoading] = useState(true);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [s, ints, t, h, r] = await Promise.all([
        api<SettingsView>("/settings"),
        api<{ integrations: Integration[] }>("/integrations/status"),
        api<{ tools: ToolSpec[] }>("/tools"),
        api<Health>("/health"),
        api<Readiness>("/ready"),
      ]);
      setSettings(s);
      setIntegrations(ints.integrations);
      setTools(t.tools);
      setHealth(h);
      setReadiness(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load settings");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const runChecks = async () => {
    setChecking(true);
    setError(null);
    try {
      const res = await api<{ integrations: Integration[] }>("/integrations/check", { method: "POST" });
      setIntegrations(res.integrations);
      setHealth(await api<Health>("/health"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Connectivity check failed");
    } finally {
      setChecking(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-[1300px] space-y-4">
        <Skeleton className="h-9 w-72" />
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-64" />
          <Skeleton className="h-64" />
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1300px]">
      <PageHeader
        eyebrow="Settings"
        title="System configuration"
        description="Configuration is environment driven and read-only from the UI. Connectivity checks call real external services and report honestly when something is unconfigured."
        actions={
          <Button variant="outline" size="sm" onClick={runChecks} loading={checking}>
            <RefreshCw className="h-4 w-4" /> Run connectivity checks
          </Button>
        }
      />

      {error ? <ErrorNotice message={error} onRetry={load} className="mb-4" /> : null}

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          ["Environment", settings?.environment ?? "—", <Server className="h-4 w-4" />],
          ["Version", settings?.version ?? health?.version ?? "—", <Layers className="h-4 w-4" />],
          ["Reasoning", settings?.llm_configured ? "Gemini live" : "Deterministic", <Cpu className="h-4 w-4" />],
          ["Active workflows", health?.active_workflows ?? 0, <Activity className="h-4 w-4" />],
        ].map(([label, value, icon]) => (
          <Card key={String(label)} className="p-4">
            <div className="flex items-center justify-between">
              <p className="label">{label}</p>
              <span className="text-steel-dark">{icon}</span>
            </div>
            <p className="mt-1.5 text-lg font-semibold capitalize text-storm-deep">{String(value)}</p>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.15fr_1fr]">
        <div className="space-y-4">
          <Card>
            <CardHeader
              title="Integrations"
              subtitle="Real status, including honest unconfigured states"
              icon={<Plug className="h-4 w-4" />}
              action={<Button size="sm" variant="outline" onClick={runChecks} loading={checking}><RefreshCw className="h-3.5 w-3.5" /> Check</Button>}
            />
            <CardBody className="space-y-2.5 pt-4">
              {integrations.map((integration) => (
                <div key={integration.name} className="rounded-xl border border-border p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-[12.5px] font-semibold text-storm">{integration.label}</p>
                      <p className="mt-0.5 break-words text-[11px] leading-relaxed text-slate-500">{integration.detail}</p>
                    </div>
                    <Badge tone={STATUS_TONE[integration.status] ?? "neutral"}>
                      {STATUS_LABEL[integration.status] ?? integration.status}
                    </Badge>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    {integration.capabilities.slice(0, 6).map((cap) => (
                      <span key={cap} className="rounded bg-ice px-1.5 py-0.5 text-[9.5px] font-medium text-slate-500">
                        {cap}
                      </span>
                    ))}
                  </div>
                  <div className="mt-1.5 flex items-center gap-3 text-[10px] text-slate-400">
                    {integration.checked_at ? <span>checked {formatDate(integration.checked_at)}</span> : <span>not checked yet</span>}
                    {integration.latency_ms !== null ? <span className="mono">{integration.latency_ms} ms</span> : null}
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Allowlisted tool registry" subtitle="The only capabilities agents can call" icon={<Terminal className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-4">
              {tools.map((tool) => (
                <div key={tool.name} className="rounded-xl border border-border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="mono text-[11.5px] font-medium text-storm">{tool.name}</span>
                      <Badge tone={tool.risk === "none" ? "neutral" : tool.requires_approval ? "warning" : "sky"}>
                        {tool.requires_approval ? `${tool.risk} · approval` : "read-only"}
                      </Badge>
                    </div>
                    <span className="mono text-[10px] text-slate-400">{tool.timeout_seconds}s · {tool.max_retries} retries</span>
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-slate-500">{tool.description}</p>
                  <div className="mt-1 flex flex-wrap gap-1 text-[9.5px] text-slate-400">
                    <span className="rounded bg-ice px-1.5 py-0.5">permission: {tool.permission}</span>
                    {tool.tags.slice(0, 4).map((tag) => (
                      <span key={tag} className="rounded bg-ice px-1.5 py-0.5">{tag}</span>
                    ))}
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Agent runtime" subtitle="Bounded and auditable" icon={<Cpu className="h-4 w-4" />} />
            <CardBody className="pt-4">
              <div className="grid grid-cols-2 gap-2 text-[11.5px]">
                {[
                  ["Primary model", settings?.llm_model],
                  ["Fallback model", settings?.llm_fallback_model],
                  ["Embedding model", settings?.embedding_model],
                  ["Max workflow steps", settings?.max_workflow_steps],
                  ["Max replans", settings?.max_replans],
                  ["LLM calls / investigation", settings?.llm_max_calls_per_investigation],
                  ["Token budget", settings?.llm_token_budget_per_investigation],
                  ["Tool timeout", `${settings?.tool_timeout_seconds}s`],
                  ["Retrieval top-k", settings?.retrieval_top_k],
                  ["Live network", settings?.live_network_enabled ? "enabled" : "disabled"],
                ].map(([label, value]) => (
                  <div key={String(label)} className="rounded-lg border border-border px-2.5 py-2">
                    <p className="text-[10px] uppercase tracking-wide text-slate-400">{label}</p>
                    <p className="mono mt-0.5 break-words text-[11px] text-storm">{String(value ?? "—")}</p>
                  </div>
                ))}
              </div>
              <div className="mt-3 space-y-1.5">
                <p className="label">Allowlisted external hosts</p>
                <div className="flex flex-wrap gap-1">
                  {(settings?.allowlisted_hosts ?? []).map((host) => (
                    <Badge key={host} tone="steel">{host}</Badge>
                  ))}
                </div>
                <p className="pt-1 text-[10.5px] leading-relaxed text-slate-400">
                  Network calls are restricted to this allowlist. Private IP ranges, link-local metadata endpoints and
                  redirects outside the list are rejected.
                </p>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Readiness" subtitle="Startup gates" icon={<ShieldCheck className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-4">
              {readiness ? (
                Object.entries(readiness.checks).map(([key, value]) => (
                  <div key={key} className="flex items-start justify-between gap-2 text-[11.5px]">
                    <span className="capitalize text-slate-600">{key.replace(/_/g, " ")}</span>
                    <span className={cn("flex items-center gap-1 text-right", value.startsWith("error") || value === "empty" ? "text-critical" : value.startsWith("not_configured") ? "text-warning" : "text-success")}>
                      {value.startsWith("error") || value === "empty" ? <XCircle className="h-3 w-3" /> : value.startsWith("not_configured") ? <AlertTriangle className="h-3 w-3" /> : <CheckCircle2 className="h-3 w-3" />}
                      <span className="font-mono text-[10.5px]">{value}</span>
                    </span>
                  </div>
                ))
              ) : (
                <Spinner />
              )}
              <div className="mt-2 rounded-lg bg-ice px-2.5 py-2 text-[10.5px] leading-relaxed text-slate-500">
                <span className="font-semibold text-storm">Knowledge backend:</span> {health?.knowledge_backend ?? "—"} ·{" "}
                <span className="font-semibold text-storm">Database:</span> {health?.database ?? "—"}
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Access control" subtitle="Roles and approval authority" icon={<Lock className="h-4 w-4" />} />
            <CardBody className="space-y-3 pt-4">
              <div>
                <p className="label mb-1.5">Approval risk matrix</p>
                <div className="space-y-1.5">
                  {Object.entries(settings?.risk_matrix ?? {}).map(([risk, roles]) => (
                    <div key={risk} className="flex items-start justify-between gap-2 rounded-lg border border-border px-2.5 py-1.5">
                      <Badge tone={risk === "critical" || risk === "high" ? "critical" : risk === "medium" ? "warning" : "sky"}>{risk}</Badge>
                      <span className="text-right text-[10.5px] text-slate-600">{roles.join(", ") || "—"}</span>
                    </div>
                  ))}
                </div>
              </div>
              <div>
                <p className="label mb-1.5">Role permissions</p>
                <div className="space-y-1.5">
                  {(settings?.roles ?? []).map((role) => (
                    <details key={role} className="rounded-lg border border-border px-2.5 py-1.5">
                      <summary className="flex cursor-pointer items-center justify-between text-[11.5px] font-medium capitalize text-storm">
                        <span className="inline-flex items-center gap-1.5"><Users className="h-3 w-3" /> {role}</span>
                        <span className="text-[10px] font-normal text-slate-400">{settings?.role_permissions[role]?.length ?? 0} permissions</span>
                      </summary>
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {(settings?.role_permissions[role] ?? []).map((permission) => (
                          <span key={permission} className="rounded bg-ice px-1.5 py-0.5 text-[9.5px] text-slate-600">{permission}</span>
                        ))}
                      </div>
                    </details>
                  ))}
                </div>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Session" subtitle="Authenticated principal" icon={<UserCheck className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-4">
              <div className="rounded-xl border border-border px-3 py-2">
                <p className="text-[12.5px] font-semibold text-storm">{user?.name}</p>
                <p className="text-[11px] text-slate-500">{user?.email}</p>
                <Badge tone="sky" className="mt-1.5">{roleLabel(user?.role)}</Badge>
              </div>
              <div className="rounded-lg bg-ice px-3 py-2 text-[10.5px] leading-relaxed text-slate-500">
                <p className="flex items-center gap-1 font-semibold text-storm"><KeyRound className="h-3 w-3" /> Authentication</p>
                <p className="mt-0.5">
                  Bearer token in the Authorization header. Tokens are never placed in URLs or logs. Passwords are hashed
                  with PBKDF2 and per-user salts.
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                className="w-full"
                onClick={() => {
                  logout();
                  navigate("/login");
                }}
              >
                <LogOut className="h-4 w-4" /> Sign out
              </Button>
            </CardBody>
          </Card>

          <div className="rounded-xl border border-border bg-white p-4">
            <p className="flex items-center gap-1.5 text-[11.5px] font-semibold text-storm">
              <AlertTriangle className="h-3.5 w-3.5 text-warning" /> Demonstration data notice
            </p>
            <p className="mt-1 text-[10.5px] leading-relaxed text-slate-500">
              Seeded knowledge documents and the GitHub adapter are fictional and labelled throughout the product. The
              health diagnostics tool performs real HTTP requests to allowlisted hosts.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
