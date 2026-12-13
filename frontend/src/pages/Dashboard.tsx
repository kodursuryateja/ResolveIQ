import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bell,
  BookOpen,
  Building2,
  CheckCircle2,
  Clock3,
  CreditCard,
  FileSearch,
  FlaskConical,
  Inbox,
  ListChecks,
  Plus,
  ShieldCheck,
  Sparkles,
  Users,
  Wrench,
} from "lucide-react";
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
import {
  LifecycleBadge,
  MetricCard,
  RoleBadge,
  SeverityBadge,
  roleLabel,
} from "../components/domain";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { duration, percent, relativeTime, titleCase } from "../lib/format";
import type {
  Approval,
  BillingSummary,
  InvestigationSummary,
  Notification,
  OverviewStats,
  Paginated,
  SettingsView,
  User,
  Vendor,
} from "../lib/types";

interface DashboardData {
  overview: OverviewStats | null;
  investigations: InvestigationSummary[];
  approvals: Approval[];
  decided: Approval[];
  notifications: Notification[];
  unread: number;
  billing: BillingSummary | null;
  members: User[];
  vendors: Vendor[];
  settings: SettingsView | null;
}

const EMPTY: DashboardData = {
  overview: null,
  investigations: [],
  approvals: [],
  decided: [],
  notifications: [],
  unread: 0,
  billing: null,
  members: [],
  vendors: [],
  settings: null,
};

const OPEN_STATES = new Set(["submitted", "triaged", "in_progress", "awaiting_customer", "awaiting_approval", "escalated"]);

export function DashboardPage() {
  const { user, has } = useAuth();
  switch (user?.role) {
    case "admin":
      return <AdminDashboard />;
    case "responder":
      return <ResponderDashboard />;
    case "approver":
      return <ApproverDashboard />;
    case "vendor":
      return <VendorDashboard />;
    default:
      return <CustomerDashboard />;
  }
}

function useDashboardData() {
  const { has } = useAuth();
  const [data, setData] = useState<DashboardData>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    const requests: Array<Promise<unknown>> = [];
    const assign = (key: keyof DashboardData, promise: Promise<unknown>) => {
      requests.push(
        promise
          .then((value) => setData((prev) => ({ ...prev, [key]: value })))
          .catch(() => undefined),
      );
    };

    assign("overview", api<OverviewStats>("/stats/overview"));
    assign("investigations", api<Paginated<InvestigationSummary>>("/investigations?page=1&page_size=50").then((r) => r.items));
    assign("notifications", api<Notification[]>("/notifications?limit=8"));
    assign("unread", api<{ unread: number }>("/notifications/unread-count").then((r) => r.unread));
    if (has("approval:read")) {
      assign("approvals", api<Approval[]>("/approvals?status=pending&limit=20"));
      assign("decided", api<Approval[]>("/approvals?status=all&limit=50").then((rows) => rows.filter((a) => a.status !== "pending")));
    }
    if (has("user:read")) {
      assign("members", api<User[]>("/admin/users?limit=200"));
    }
    if (has("vendor:read")) {
      assign("vendors", api<Vendor[]>("/admin/vendors"));
    }
    if (has("billing:read")) {
      assign("billing", api<BillingSummary>("/billing/summary"));
    }
    if (has("settings:read")) {
      assign("settings", api<SettingsView>("/settings"));
    }

    try {
      await Promise.all(requests);
    } finally {
      setLoading(false);
    }
  }, [has]);

  useEffect(() => {
    void load();
  }, [load]);

  return { data, loading, error, reload: load };
}

/* -------------------------------------------------------------------------- */
/* Shared panels                                                              */
/* -------------------------------------------------------------------------- */
function RequestList({
  items,
  emptyTitle,
  emptyDescription,
  showAssignee = false,
}: {
  items: InvestigationSummary[];
  emptyTitle: string;
  emptyDescription: string;
  showAssignee?: boolean;
}) {
  if (items.length === 0) {
    return (
      <EmptyState
        icon={<Inbox className="h-5 w-5" />}
        title={emptyTitle}
        description={emptyDescription}
      />
    );
  }
  return (
    <div className="divide-y divide-border">
      {items.map((incident) => (
        <Link
          key={incident.id}
          to={`/investigations/${incident.id}`}
          className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-ice/70"
        >
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mono text-[10.5px] text-slate-400">{incident.incident_key}</span>
              <LifecycleBadge status={incident.lifecycle_status} />
              <SeverityBadge severity={incident.severity} />
              {incident.priority !== "medium" ? <Badge tone="warning">{incident.priority}</Badge> : null}
            </div>
            <p className="mt-1 truncate text-[13px] font-medium text-storm">{incident.title}</p>
            <p className="mt-0.5 truncate text-[11.5px] text-slate-500">
              {showAssignee
                ? `${incident.assigned_to_name ?? incident.assigned_vendor_name ?? "Unassigned"} · `
                : ""}
              {incident.created_by_name} · {relativeTime(incident.created_at)}
            </p>
          </div>
          <ArrowRight className="h-4 w-4 shrink-0 text-slate-300" />
        </Link>
      ))}
    </div>
  );
}

function LifecycleDistribution({ overview }: { overview: OverviewStats | null }) {
  const rows = Object.entries(overview?.by_lifecycle ?? {}).sort((a, b) => b[1] - a[1]);
  const max = Math.max(...rows.map(([, v]) => v), 1);
  return (
    <div className="space-y-2.5">
      {rows.length === 0 ? (
        <p className="py-4 text-center text-[12px] text-slate-500">Lifecycle data appears after the first request.</p>
      ) : (
        rows.map(([status, value]) => (
          <div key={status}>
            <div className="mb-1 flex items-center justify-between text-[11.5px]">
              <span className="text-slate-600">{titleCase(status.replace(/_/g, " "))}</span>
              <span className="mono text-slate-500">{value}</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
              <div className="h-full rounded-full bg-steel" style={{ width: `${(value / max) * 100}%` }} />
            </div>
          </div>
        ))
      )}
    </div>
  );
}

function NotificationPanel({ items, unread }: { items: Notification[]; unread: number }) {
  return (
    <Card>
      <CardHeader
        title="Updates"
        subtitle={`${unread} unread notification${unread === 1 ? "" : "s"}`}
        icon={<Bell className="h-4 w-4" />}
        action={
          <Link to="/notifications" className="text-[12px] font-medium text-steel-dark hover:text-storm">
            Open
          </Link>
        }
      />
      {items.length === 0 ? (
        <div className="px-5 py-7 text-center">
          <CheckCircle2 className="mx-auto mb-2 h-5 w-5 text-success" />
          <p className="text-[12.5px] font-medium text-storm">Nothing new</p>
          <p className="mt-0.5 text-[11.5px] text-slate-500">Status changes and approvals appear here.</p>
        </div>
      ) : (
        <div className="divide-y divide-border">
          {items.map((notification) => (
            <Link
              key={notification.id}
              to={notification.link ?? "/notifications"}
              className="block px-4 py-2.5 transition-colors hover:bg-ice/70"
            >
              <div className="flex items-start gap-2">
                <span className={notification.read_at ? "mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-slate-200" : "mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-steel"} />
                <div className="min-w-0">
                  <p className="truncate text-[12px] font-medium text-storm">{notification.title}</p>
                  <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-500">{notification.body}</p>
                  <p className="mt-1 text-[10px] text-slate-400">{relativeTime(notification.created_at)}</p>
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </Card>
  );
}

function PageError({ error, onRetry }: { error: string | null; onRetry: () => void }) {
  if (!error) return null;
  return <ErrorNotice message={error} onRetry={onRetry} className="mb-4" />;
}

function loadingCard() {
  return (
    <Card className="p-5">
      <Skeleton className="h-3 w-24" />
      <Skeleton className="mt-3 h-7 w-16" />
      <Skeleton className="mt-2 h-3 w-40" />
    </Card>
  );
}

/* -------------------------------------------------------------------------- */
/* Customer                                                                   */
/* -------------------------------------------------------------------------- */
function CustomerDashboard() {
  const { user, has } = useAuth();
  const navigate = useNavigate();
  const { data, loading, error, reload } = useDashboardData();
  const open = data.investigations.filter((i) => OPEN_STATES.has(i.lifecycle_status));
  const resolved = data.investigations.filter((i) => i.lifecycle_status === "resolved" || i.lifecycle_status === "closed");
  const awaiting = data.overview?.awaiting_customer ?? 0;

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="My service workspace"
        title={`Hello, ${user?.name?.split(" ")[0] ?? "there"}`}
        description={`${user?.org_name ?? "Your organisation"} · Raise requests, follow progress and respond when the team needs you.`}
        actions={
          has("investigation:create") ? (
            <Button size="sm" onClick={() => navigate("/investigations/new")}>
              <Plus className="h-4 w-4" /> Raise a request
            </Button>
          ) : undefined
        }
      />
      <PageError error={error} onRetry={reload} />

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {loading ? (
          <>{loadingCard()}{loadingCard()}{loadingCard()}{loadingCard()}</>
        ) : (
          <>
            <MetricCard label="Open requests" value={open.length} hint={`${data.overview?.total ?? 0} raised in total`} icon={<FileSearch className="h-4 w-4" />} />
            <MetricCard
              label="Awaiting your input"
              value={awaiting}
              hint={awaiting ? "The team needs more detail to continue" : "Nothing is blocked on you"}
              icon={<Clock3 className="h-4 w-4" />}
              tone={awaiting ? "warning" : "success"}
            />
            <MetricCard label="Resolved" value={resolved.length} hint="Resolved or closed requests" icon={<CheckCircle2 className="h-4 w-4" />} tone="success" />
            <MetricCard label="Unread updates" value={data.unread} hint="In-app notifications only" icon={<Bell className="h-4 w-4" />} tone={data.unread ? "warning" : "neutral"} />
          </>
        )}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader
              title="My recent requests"
              subtitle="Only requests you raised are visible here"
              icon={<FileSearch className="h-4 w-4" />}
              action={<Link to="/incidents" className="text-[12px] font-medium text-steel-dark hover:text-storm">View all</Link>}
            />
            {loading ? (
              <div className="space-y-2 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14 w-full" />)}</div>
            ) : (
              <RequestList
                items={data.investigations.slice(0, 6)}
                emptyTitle="No requests yet"
                emptyDescription="Raise a service request and track its full lifecycle here."
              />
            )}
          </Card>

          <Card>
            <CardHeader title="How your request progresses" subtitle="Every change is persisted and auditable" icon={<ListChecks className="h-4 w-4" />} />
            <CardBody className="grid gap-3 sm:grid-cols-2">
              {[
                ["Submitted", "Your request enters the organisation queue and responders are notified."],
                ["Triaged & in progress", "A responder or vendor is assigned and the agentic investigation begins."],
                ["Awaiting your input", "If the request is ambiguous, you are asked for the missing detail."],
                ["Resolved & closed", "You receive the report and can close the request once satisfied."],
              ].map(([title, body], index) => (
                <div key={title} className="flex gap-2.5 rounded-lg border border-border bg-ice px-3 py-2.5">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-storm text-[10px] font-semibold text-white">
                    {index + 1}
                  </span>
                  <div>
                    <p className="text-[11.5px] font-semibold text-storm">{title}</p>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-slate-500">{body}</p>
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
        </div>

        <div className="space-y-4">
          <NotificationPanel items={data.notifications} unread={data.unread} />
          <Card>
            <CardHeader title="Your plan" subtitle="Read-only demonstration" icon={<CreditCard className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-4">
              <p className="text-[12.5px] font-medium text-storm">{data.billing?.plan_name ?? "Enterprise"}</p>
              <div className="flex items-center justify-between text-[11.5px] text-slate-600">
                <span>Requests used</span>
                <span className="mono">{data.billing?.requests_used ?? 0} / {data.billing?.included_requests ?? "—"}</span>
              </div>
              <ProgressBar
                value={data.billing?.included_requests ? Math.min(1, data.billing.requests_used / data.billing.included_requests) : 0}
              />
              <Link to="/billing" className="inline-flex items-center gap-1 pt-1 text-[11px] font-medium text-steel-dark">
                View plan & usage <ArrowRight className="h-3 w-3" />
              </Link>
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Responder                                                                  */
/* -------------------------------------------------------------------------- */
function ResponderDashboard() {
  const { user, has } = useAuth();
  const navigate = useNavigate();
  const { data, loading, error, reload } = useDashboardData();
  const queue = useMemo(
    () =>
      [...data.investigations]
        .filter((i) => OPEN_STATES.has(i.lifecycle_status))
        .sort((a, b) => {
          const weight: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };
          return (weight[a.priority] ?? 2) - (weight[b.priority] ?? 2);
        }),
    [data.investigations],
  );
  const mine = queue.filter((i) => i.assigned_to === user?.id);

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="IT operations"
        title="Responder command centre"
        description={`${user?.org_name ?? "Organisation"} · Triage the queue, run agentic investigations and keep every action auditable.`}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => navigate("/knowledge")}>
              <BookOpen className="h-4 w-4" /> Knowledge
            </Button>
            {has("investigation:create") ? (
              <Button size="sm" onClick={() => navigate("/investigations/new")}>
                <Plus className="h-4 w-4" /> Log request
              </Button>
            ) : null}
          </>
        }
      />
      <PageError error={error} onRetry={reload} />

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {loading ? (
          <>{loadingCard()}{loadingCard()}{loadingCard()}{loadingCard()}{loadingCard()}</>
        ) : (
          <>
            <MetricCard label="Assigned to me" value={data.overview?.assigned_to_me ?? 0} hint="Requests where you are the owner" icon={<Wrench className="h-4 w-4" />} />
            <MetricCard label="Unassigned queue" value={data.overview?.unassigned ?? 0} hint="Awaiting triage or ownership" icon={<Inbox className="h-4 w-4" />} tone={data.overview?.unassigned ? "warning" : "success"} />
            <MetricCard label="In progress" value={data.overview?.by_lifecycle?.in_progress ?? 0} hint="Active investigations" icon={<Activity className="h-4 w-4" />} />
            <MetricCard label="Pending approvals" value={data.approvals.length} hint="Sensitive actions paused" icon={<ShieldCheck className="h-4 w-4" />} tone={data.approvals.length ? "warning" : "success"} />
            <MetricCard
              label="Verified resolution rate"
              value={percent(data.overview?.verified_resolution_rate, 0)}
              hint={`${data.overview?.verified_resolutions ?? 0} verified resolved`}
              icon={<CheckCircle2 className="h-4 w-4" />}
              tone="success"
            />
          </>
        )}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader
              title="Priority queue"
              subtitle="Open requests ordered by priority"
              icon={<AlertTriangle className="h-4 w-4" />}
              action={<Link to="/incidents" className="text-[12px] font-medium text-steel-dark hover:text-storm">Full queue</Link>}
            />
            {loading ? (
              <div className="space-y-2 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14 w-full" />)}</div>
            ) : (
              <RequestList items={queue.slice(0, 7)} showAssignee emptyTitle="Queue is clear" emptyDescription="No open requests are waiting for triage." />
            )}
          </Card>

          <Card>
            <CardHeader title="My active work" subtitle="Requests assigned to you" icon={<Wrench className="h-4 w-4" />} />
            {loading ? (
              <div className="space-y-2 p-4">{[0, 1].map((i) => <Skeleton key={i} className="h-14 w-full" />)}</div>
            ) : (
              <RequestList items={mine.slice(0, 5)} emptyTitle="Nothing assigned to you" emptyDescription="Pick up a request from the priority queue." />
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Lifecycle distribution" subtitle="Tenant-scoped request states" icon={<Activity className="h-4 w-4" />} />
            <CardBody className="pt-4">
              <LifecycleDistribution overview={data.overview} />
            </CardBody>
          </Card>
          <NotificationPanel items={data.notifications} unread={data.unread} />
          <Card>
            <CardHeader title="Runbook access" subtitle="Organisation + shared corpus" icon={<BookOpen className="h-4 w-4" />} />
            <CardBody className="pt-4">
              <p className="text-[11.5px] leading-relaxed text-slate-600">
                Retrieval is filtered to your organisation and the shared demonstration corpus. Private tenant documents
                never appear in another tenant's results.
              </p>
              <Link to="/knowledge" className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-steel-dark">
                Open knowledge base <ArrowRight className="h-3 w-3" />
              </Link>
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Approver                                                                   */
/* -------------------------------------------------------------------------- */
function ApproverDashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { data, loading, error, reload } = useDashboardData();
  const highRisk = data.approvals.filter((a) => a.risk === "high" || a.risk === "critical");
  const approved = data.decided.filter((a) => a.status === "approved");
  const rejected = data.decided.filter((a) => a.status === "rejected");

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Change governance"
        title="Approval desk"
        description={`${user?.org_name ?? "Organisation"} · Separation of duties is enforced server-side; you cannot approve a request you raised.`}
        actions={
          <Button size="sm" onClick={() => navigate("/approvals")}>
            <ShieldCheck className="h-4 w-4" /> Open approval queue
          </Button>
        }
      />
      <PageError error={error} onRetry={reload} />

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {loading ? (
          <>{loadingCard()}{loadingCard()}{loadingCard()}{loadingCard()}</>
        ) : (
          <>
            <MetricCard label="Pending decisions" value={data.approvals.length} hint="Actions blocked until decided" icon={<ShieldCheck className="h-4 w-4" />} tone={data.approvals.length ? "warning" : "success"} />
            <MetricCard label="High / critical risk" value={highRisk.length} hint="Requires your authority" icon={<AlertTriangle className="h-4 w-4" />} tone={highRisk.length ? "critical" : "neutral"} />
            <MetricCard label="Approved" value={approved.length} hint="Recorded in the audit trail" icon={<CheckCircle2 className="h-4 w-4" />} tone="success" />
            <MetricCard label="Rejected" value={rejected.length} hint="Nothing was executed" icon={<AlertTriangle className="h-4 w-4" />} />
          </>
        )}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader
              title="Waiting on a decision"
              subtitle="Parameter changes invalidate approval automatically"
              icon={<ShieldCheck className="h-4 w-4" />}
              action={<Link to="/approvals" className="text-[12px] font-medium text-steel-dark hover:text-storm">Open</Link>}
            />
            {loading ? (
              <div className="space-y-2 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>
            ) : data.approvals.length === 0 ? (
              <EmptyState icon={<CheckCircle2 className="h-5 w-5" />} title="Nothing waiting" description="No sensitive action is currently blocked on approval." />
            ) : (
              <div className="divide-y divide-border">
                {data.approvals.map((approval) => (
                  <Link key={approval.id} to="/approvals" className="block px-4 py-3 transition-colors hover:bg-ice/70">
                    <div className="flex items-center justify-between gap-2">
                      <span className="mono text-[10.5px] text-slate-400">{approval.incident_key}</span>
                      <Badge tone={approval.risk === "high" || approval.risk === "critical" ? "critical" : "warning"}>{approval.risk} risk</Badge>
                    </div>
                    <p className="mt-1 truncate text-[12.5px] font-medium text-storm">{titleCase(approval.action_type)}</p>
                    <p className="mt-0.5 truncate text-[11px] text-slate-500">{approval.target}</p>
                    <p className="mt-1 text-[10.5px] text-slate-400">
                      {approval.can_decide
                        ? "You can decide this"
                        : approval.decision_blocked_reason === "separation_of_duties"
                          ? "You raised this request — a different approver must decide"
                          : approval.decision_blocked_reason === "risk_ceiling"
                            ? "Above your approval risk ceiling"
                            : approval.decision_blocked_reason === "missing_permission"
                              ? "Your role cannot approve"
                              : "Waiting for a different approver"}{" "}
                      · {relativeTime(approval.requested_at)}
                    </p>
                  </Link>
                ))}
              </div>
            )}
          </Card>

          <Card>
            <CardHeader title="Recent decisions" subtitle="Immutable record of approvals and rejections" icon={<ListChecks className="h-4 w-4" />} />
            {loading ? (
              <div className="space-y-2 p-4">{[0, 1].map((i) => <Skeleton key={i} className="h-12 w-full" />)}</div>
            ) : data.decided.length === 0 ? (
              <p className="px-5 py-6 text-center text-[12px] text-slate-500">No decisions have been recorded yet.</p>
            ) : (
              <div className="divide-y divide-border">
                {data.decided.slice(0, 6).map((approval) => (
                  <div key={approval.id} className="flex items-center justify-between gap-2 px-4 py-2.5">
                    <div className="min-w-0">
                      <p className="truncate text-[12px] font-medium text-storm">{titleCase(approval.action_type)}</p>
                      <p className="truncate text-[10.5px] text-slate-500">{approval.incident_key} · {approval.decided_by_name ?? "—"}</p>
                    </div>
                    <Badge tone={approval.status === "approved" ? "success" : approval.status === "rejected" ? "critical" : "warning"}>{approval.status}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Approval authority" subtitle="Risk ceilings by role" icon={<ShieldCheck className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-4">
              {[
                ["Approver", "low · medium · high"],
                ["Administrator", "low · medium · high · critical"],
                ["Responder", "low · medium"],
                ["Business user / vendor", "no approval authority"],
              ].map(([role, scope]) => (
                <div key={role} className="rounded-lg border border-border bg-ice px-2.5 py-2">
                  <p className="text-[11.5px] font-semibold text-storm">{role}</p>
                  <p className="mt-0.5 text-[11px] text-slate-500">{scope}</p>
                </div>
              ))}
            </CardBody>
          </Card>
          <NotificationPanel items={data.notifications} unread={data.unread} />
        </div>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Administrator                                                              */
/* -------------------------------------------------------------------------- */
function AdminDashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { data, loading, error, reload } = useDashboardData();
  const roleCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const member of data.members) counts.set(member.role, (counts.get(member.role) ?? 0) + 1);
    return [...counts.entries()].sort((a, b) => b[1] - a[1]);
  }, [data.members]);
  const active = data.overview?.total
    ? Object.entries(data.overview.by_lifecycle).filter(([k]) => OPEN_STATES.has(k)).reduce((sum, [, v]) => sum + v, 0)
    : 0;

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Administration"
        title={`${user?.org_name ?? "Organisation"} control room`}
        description="Members, roles, tenant data and platform health. Administrators are scoped to their own organisation."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => navigate("/admin")}>
              <Users className="h-4 w-4" /> Manage users
            </Button>
            <Button size="sm" onClick={() => navigate("/incidents")}>
              <FileSearch className="h-4 w-4" /> All requests
            </Button>
          </>
        }
      />
      <PageError error={error} onRetry={reload} />

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {loading ? (
          <>{loadingCard()}{loadingCard()}{loadingCard()}{loadingCard()}{loadingCard()}</>
        ) : (
          <>
            <MetricCard label="Organisation members" value={data.members.length} hint="Active and inactive accounts" icon={<Users className="h-4 w-4" />} />
            <MetricCard label="Active requests" value={active} hint={`${data.overview?.total ?? 0} total in this tenant`} icon={<Activity className="h-4 w-4" />} />
            <MetricCard label="Pending approvals" value={data.approvals.length} hint="Blocked sensitive actions" icon={<ShieldCheck className="h-4 w-4" />} tone={data.approvals.length ? "warning" : "success"} />
            <MetricCard label="Verified resolution rate" value={percent(data.overview?.verified_resolution_rate, 0)} hint={`${data.overview?.verified_resolutions ?? 0} verified`} icon={<CheckCircle2 className="h-4 w-4" />} tone="success" />
            <MetricCard
              label="Plan seats used"
              value={`${data.billing?.seats_used ?? data.members.length}/${data.billing?.included_seats ?? "—"}`}
              hint={data.billing?.plan_name ?? "Enterprise demonstration"}
              icon={<CreditCard className="h-4 w-4" />}
            />
          </>
        )}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader
              title="Tenant activity"
              subtitle="Only this organisation's records are returned"
              icon={<FileSearch className="h-4 w-4" />}
              action={<Link to="/incidents" className="text-[12px] font-medium text-steel-dark hover:text-storm">View all</Link>}
            />
            {loading ? (
              <div className="space-y-2 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14 w-full" />)}</div>
            ) : (
              <RequestList items={data.investigations.slice(0, 7)} showAssignee emptyTitle="No tenant activity" emptyDescription="Requests raised by this organisation appear here." />
            )}
          </Card>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Card>
              <CardHeader title="Role distribution" subtitle="Members in this organisation" icon={<Users className="h-4 w-4" />} />
              <CardBody className="pt-4">
                {roleCounts.length === 0 ? (
                  <p className="py-4 text-center text-[12px] text-slate-500">No members loaded.</p>
                ) : (
                  <div className="space-y-2.5">
                    {roleCounts.map(([role, count]) => {
                      const max = Math.max(...roleCounts.map(([, c]) => c), 1);
                      return (
                        <div key={role}>
                          <div className="mb-1 flex items-center justify-between text-[11.5px]">
                            <span className="text-slate-600">{roleLabel(role)}</span>
                            <span className="mono text-slate-500">{count}</span>
                          </div>
                          <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                            <div className="h-full rounded-full bg-steel" style={{ width: `${(count / max) * 100}%` }} />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader title="Platform state" subtitle="Honest live / demo indicators" icon={<Sparkles className="h-4 w-4" />} />
              <CardBody className="space-y-2 pt-4">
                <div className="flex items-center justify-between text-[11.5px]">
                  <span className="text-slate-600">Reasoning mode</span>
                  <Badge tone={data.settings?.llm_configured ? "success" : "warning"}>
                    {data.settings?.llm_configured ? "live Gemini" : "deterministic"}
                  </Badge>
                </div>
                <div className="flex items-center justify-between text-[11.5px]">
                  <span className="text-slate-600">Knowledge backend</span>
                  <span className="mono text-storm">{data.settings?.embedding_model ?? "—"}</span>
                </div>
                <div className="flex items-center justify-between text-[11.5px]">
                  <span className="text-slate-600">Demo accounts</span>
                  <Badge tone={data.settings?.demo_users_enabled ? "warning" : "success"}>
                    {data.settings?.demo_users_enabled ? "enabled" : "disabled"}
                  </Badge>
                </div>
                <div className="flex items-center justify-between text-[11.5px]">
                  <span className="text-slate-600">Billing</span>
                  <Badge tone="warning">read-only demo</Badge>
                </div>
                <Link to="/settings" className="inline-flex items-center gap-1 pt-1 text-[11px] font-medium text-steel-dark">
                  Platform settings <ArrowRight className="h-3 w-3" />
                </Link>
              </CardBody>
            </Card>
          </div>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Quick actions" subtitle="Organisation-scoped administration" icon={<Building2 className="h-4 w-4" />} />
            <CardBody className="grid gap-2 pt-4">
              {[
                ["/admin", "Users, roles & vendors", <Users key="u" className="h-3.5 w-3.5" />],
                ["/billing", "Plan & usage", <CreditCard key="b" className="h-3.5 w-3.5" />],
                ["/audit", "Audit trail", <FileSearch key="a" className="h-3.5 w-3.5" />],
                ["/evaluation", "Evaluation lab", <FlaskConical key="e" className="h-3.5 w-3.5" />],
                ["/knowledge", "Knowledge base", <BookOpen key="k" className="h-3.5 w-3.5" />],
              ].map(([to, label, icon]) => (
                <Link key={String(to)} to={String(to)} className="flex items-center justify-between rounded-lg border border-border bg-ice px-2.5 py-2 text-[11.5px] font-medium text-storm hover:border-steel/50">
                  <span className="flex items-center gap-2">{icon}{label}</span>
                  <ArrowRight className="h-3 w-3 text-slate-400" />
                </Link>
              ))}
            </CardBody>
          </Card>
          <NotificationPanel items={data.notifications} unread={data.unread} />
        </div>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Vendor                                                                     */
/* -------------------------------------------------------------------------- */
function VendorDashboard() {
  const { user, has } = useAuth();
  const navigate = useNavigate();
  const { data, loading, error, reload } = useDashboardData();
  const vendor = data.vendors.find((v) => v.id === user?.vendor_id);
  const assigned = data.investigations;
  const open = assigned.filter((i) => OPEN_STATES.has(i.lifecycle_status));

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Vendor portal"
        title={vendor?.name ?? "Service provider workspace"}
        description={`${user?.org_name ?? "Organisation"} · You can only see requests assigned to your vendor account.`}
        actions={
          has("knowledge:read") ? (
            <Button variant="outline" size="sm" onClick={() => navigate("/knowledge")}>
              <BookOpen className="h-4 w-4" /> Shared knowledge
            </Button>
          ) : undefined
        }
      />
      <PageError error={error} onRetry={reload} />

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {loading ? (
          <>{loadingCard()}{loadingCard()}{loadingCard()}{loadingCard()}</>
        ) : (
          <>
            <MetricCard label="Assigned requests" value={assigned.length} hint="Scoped to your vendor account" icon={<FileSearch className="h-4 w-4" />} />
            <MetricCard label="Open work" value={open.length} hint="Awaiting vendor action" icon={<Activity className="h-4 w-4" />} tone={open.length ? "warning" : "success"} />
            <MetricCard label="Resolved" value={assigned.filter((i) => i.lifecycle_status === "resolved" || i.lifecycle_status === "closed").length} hint="Completed assignments" icon={<CheckCircle2 className="h-4 w-4" />} tone="success" />
            <MetricCard label="Unread updates" value={data.unread} hint="Messages and status changes" icon={<Bell className="h-4 w-4" />} tone={data.unread ? "warning" : "neutral"} />
          </>
        )}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader
              title="Assigned work"
              subtitle="Requests explicitly assigned to your vendor"
              icon={<Wrench className="h-4 w-4" />}
              action={<Link to="/incidents" className="text-[12px] font-medium text-steel-dark hover:text-storm">View all</Link>}
            />
            {loading ? (
              <div className="space-y-2 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14 w-full" />)}</div>
            ) : (
              <RequestList items={assigned.slice(0, 8)} showAssignee emptyTitle="No assignments yet" emptyDescription="When a responder assigns a request to your vendor, it appears here." />
            )}
          </Card>

          <Card>
            <CardHeader title="Collaboration rules" subtitle="You see only what you are assigned" icon={<ShieldCheck className="h-4 w-4" />} />
            <CardBody className="grid gap-3 sm:grid-cols-2">
              {[
                ["Assigned only", "Unassigned requests and other vendors' work are never returned by the API."],
                ["Tenant scoped", "Your account belongs to one organisation; cross-tenant records return 404."],
                ["No approval authority", "Vendors can comment and investigate but cannot approve actions."],
                ["Shared corpus", "Only public demonstration knowledge is retrievable for vendor accounts."],
              ].map(([title, body]) => (
                <div key={title} className="rounded-lg border border-border bg-ice px-3 py-2.5">
                  <p className="text-[11.5px] font-semibold text-storm">{title}</p>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-slate-500">{body}</p>
                </div>
              ))}
            </CardBody>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Vendor profile" subtitle="Account record" icon={<Building2 className="h-4 w-4" />} />
            <CardBody className="space-y-2 pt-4">
              <div className="flex items-center justify-between"><span className="text-[11.5px] text-slate-500">Vendor</span><span className="text-[12px] font-medium text-storm">{vendor?.name ?? "—"}</span></div>
              <div className="flex items-center justify-between"><span className="text-[11.5px] text-slate-500">Category</span><span className="text-[12px] text-storm">{vendor?.service_category ?? "—"}</span></div>
              <div className="flex items-center justify-between"><span className="text-[11.5px] text-slate-500">Contact</span><span className="truncate text-[12px] text-storm">{vendor?.contact_email ?? "—"}</span></div>
              <div className="flex items-center justify-between"><span className="text-[11.5px] text-slate-500">Your role</span><RoleBadge role={user?.role ?? "vendor"} /></div>
              {vendor?.is_demo ? <Badge tone="warning">demonstration vendor</Badge> : null}
            </CardBody>
          </Card>
          <NotificationPanel items={data.notifications} unread={data.unread} />
        </div>
      </div>
    </div>
  );
}
