import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  Bell,
  CheckCheck,
  CheckCircle2,
  Inbox,
  RefreshCw,
  Trash2,
  XCircle,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Skeleton,
} from "../components/ui/primitives";
import { api, ApiError } from "../lib/api";
import { formatDateTime, relativeTime, titleCase } from "../lib/format";
import type { Notification } from "../lib/types";

const DECISION_TONE: Record<string, "success" | "critical" | "warning" | "neutral"> = {
  approved: "success",
  rejected: "critical",
  changes_requested: "warning",
};

function DecisionIcon({ decision, className }: { decision: string | null; className?: string }) {
  if (decision === "approved") return <CheckCircle2 className={className} />;
  if (decision === "rejected") return <XCircle className={className} />;
  if (decision === "changes_requested") return <RefreshCw className={className} />;
  return <Bell className={className} />;
}

export function NotificationsPage() {
  const navigate = useNavigate();
  const [items, setItems] = useState<Notification[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setItems(await api<Notification[]>("/notifications?limit=100"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load notifications");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const onNotification = () => void load();
    window.addEventListener("resolveiq:notification", onNotification);
    return () => window.removeEventListener("resolveiq:notification", onNotification);
  }, [load]);

  const markAll = async () => {
    setBusy(true);
    try {
      await api("/notifications/read-all", { method: "POST" });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to mark notifications read");
    } finally {
      setBusy(false);
    }
  };

  const markOne = async (id: string) => {
    try {
      await api(`/notifications/${id}/read`, { method: "POST" });
      setItems((prev) => prev.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to update the notification");
    }
  };

  const remove = async (id: string) => {
    try {
      await api(`/notifications/${id}`, { method: "DELETE" });
      setItems((prev) => prev.filter((n) => n.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to delete the notification");
    }
  };

  const openRequest = async (notification: Notification) => {
    await markOne(notification.id);
    if (notification.link) navigate(notification.link);
  };

  const unread = items.filter((n) => !n.read_at).length;

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        eyebrow="Notifications"
        title="Your in-app inbox"
        description="Approval decisions, status changes and collaboration messages for your account. ResolveIQ sends no email or SMS in this phase."
        actions={
          items.length > 0 ? (
            <Button variant="outline" size="sm" onClick={() => void markAll()} loading={busy} disabled={unread === 0}>
              <CheckCheck className="h-4 w-4" /> Mark all read
            </Button>
          ) : undefined
        }
      />
      {error ? <ErrorNotice message={error} onRetry={load} className="mb-4" /> : null}

      <Card>
        {loading ? (
          <div className="space-y-2 p-4">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-16 w-full" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={<Inbox className="h-5 w-5" />}
            title="No notifications"
            description="When a request changes state or an approval decision is made, it appears here."
          />
        ) : (
          <ul className="divide-y divide-border">
            {items.map((notification) => (
              <li key={notification.id} className={notification.read_at ? "bg-white" : "bg-sky-pale/25"}>
                <div className="flex items-start gap-3 px-4 py-4">
                  <DecisionIcon
                    decision={notification.decision}
                    className={
                      notification.decision === "approved"
                        ? "mt-0.5 h-5 w-5 shrink-0 text-emerald-600"
                        : notification.decision === "rejected"
                          ? "mt-0.5 h-5 w-5 shrink-0 text-critical"
                          : notification.decision === "changes_requested"
                            ? "mt-0.5 h-5 w-5 shrink-0 text-amber-600"
                            : "mt-0.5 h-5 w-5 shrink-0 text-steel-dark"
                    }
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[13px] font-semibold text-storm-deep">{notification.title}</span>
                      {notification.decision ? (
                        <Badge tone={DECISION_TONE[notification.decision] ?? "neutral"}>
                          {titleCase(notification.decision)}
                        </Badge>
                      ) : (
                        <Badge tone={notification.type.includes("approval") ? "warning" : "neutral"}>
                          {notification.type.replace(/_/g, " ")}
                        </Badge>
                      )}
                      {!notification.read_at ? (
                        <span className="inline-flex items-center gap-1 text-[10px] font-medium text-steel-dark">
                          <span className="h-1.5 w-1.5 rounded-full bg-steel" aria-hidden /> Unread
                        </span>
                      ) : null}
                    </div>

                    <p className="mt-1.5 whitespace-pre-wrap break-words text-[12px] leading-relaxed text-slate-600">
                      {notification.body}
                    </p>

                    {notification.request_id || notification.approval_id ? (
                      <dl className="mt-2.5 grid gap-x-4 gap-y-1.5 text-[10.5px] sm:grid-cols-2">
                        {notification.request_id ? (
                          <div>
                            <dt className="text-slate-400">Request ID</dt>
                            <dd className="mono text-storm">{notification.request_id}</dd>
                          </div>
                        ) : null}
                        {notification.approval_id ? (
                          <div>
                            <dt className="text-slate-400">Approval ID</dt>
                            <dd className="mono break-all text-storm">{notification.approval_id}</dd>
                          </div>
                        ) : null}
                        {notification.request_title ? (
                          <div className="sm:col-span-2">
                            <dt className="text-slate-400">Request</dt>
                            <dd className="text-storm">{notification.request_title}</dd>
                          </div>
                        ) : null}
                        {notification.actor_name ? (
                          <div>
                            <dt className="text-slate-400">Decision by</dt>
                            <dd className="text-storm">{notification.actor_name}</dd>
                          </div>
                        ) : null}
                        {notification.request_status ? (
                          <div>
                            <dt className="text-slate-400">Request status</dt>
                            <dd className="text-storm">{titleCase(notification.request_status)}</dd>
                          </div>
                        ) : null}
                        {notification.decision_note ? (
                          <div className="sm:col-span-2">
                            <dt className="text-slate-400">Decision reason</dt>
                            <dd className="text-storm">{notification.decision_note}</dd>
                          </div>
                        ) : null}
                      </dl>
                    ) : null}

                    <div className="mt-2 flex flex-wrap items-center gap-3 text-[10.5px] text-slate-400">
                      <span>{formatDateTime(notification.created_at)}</span>
                      <span>· {relativeTime(notification.created_at)}</span>
                      {notification.read_at ? <span>· Read</span> : null}
                    </div>
                  </div>

                  <div className="flex shrink-0 flex-col items-end gap-1.5">
                    {notification.link ? (
                      <Button variant="outline" size="sm" onClick={() => void openRequest(notification)}>
                        View request <ArrowRight className="h-3.5 w-3.5" />
                      </Button>
                    ) : null}
                    {!notification.read_at ? (
                      <Button variant="ghost" size="sm" onClick={() => void markOne(notification.id)}>
                        <CheckCheck className="h-3.5 w-3.5" /> Mark read
                      </Button>
                    ) : null}
                    <button
                      onClick={() => void remove(notification.id)}
                      className="rounded-md p-1.5 text-slate-400 hover:bg-red-50 hover:text-critical"
                      aria-label="Delete notification"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <p className="mt-3 flex items-center gap-1.5 text-[11px] text-slate-400">
        <Bell className="h-3 w-3" /> Notifications are stored per user and tenant-scoped. Opening a notification
        re-checks the same resource authorization as normal navigation.
      </p>
    </div>
  );
}
