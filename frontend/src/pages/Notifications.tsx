import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bell, CheckCheck, Inbox, Trash2 } from "lucide-react";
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
import { relativeTime } from "../lib/format";
import type { Notification } from "../lib/types";

export function NotificationsPage() {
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

  const unread = items.filter((n) => !n.read_at).length;

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        eyebrow="Notifications"
        title="Your in-app inbox"
        description="Status changes, approvals and collaboration messages. ResolveIQ sends no email or SMS in this phase."
        actions={
          items.length > 0 ? (
            <Button variant="outline" size="sm" onClick={markAll} loading={busy} disabled={unread === 0}>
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
            description="When a request changes state or someone sends you a message, it appears here."
          />
        ) : (
          <ul className="divide-y divide-border">
            {items.map((notification) => (
              <li key={notification.id} className={notification.read_at ? "bg-white" : "bg-ice/40"}>
                <div className="flex items-start gap-3 px-4 py-3">
                  <span className={notification.read_at ? "mt-1 h-2 w-2 shrink-0 rounded-full bg-slate-300" : "mt-1 h-2 w-2 shrink-0 rounded-full bg-steel"}>
                    <span className="sr-only">{notification.read_at ? "Read" : "Unread"}</span>
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      {notification.link ? (
                        <Link to={notification.link} className="truncate text-[13px] font-medium text-storm hover:text-steel-dark">
                          {notification.title}
                        </Link>
                      ) : (
                        <span className="truncate text-[13px] font-medium text-storm">{notification.title}</span>
                      )}
                      <Badge tone={notification.type.includes("approval") ? "warning" : "neutral"}>{notification.type.replace(/_/g, " ")}</Badge>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap break-words text-[12px] leading-relaxed text-slate-600">{notification.body}</p>
                    <p className="mt-1 text-[10.5px] text-slate-400">{relativeTime(notification.created_at)}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    {!notification.read_at ? (
                      <Button variant="ghost" size="sm" onClick={() => markOne(notification.id)}>
                        <CheckCheck className="h-3.5 w-3.5" /> Read
                      </Button>
                    ) : null}
                    <button
                      onClick={() => remove(notification.id)}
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
        <Bell className="h-3 w-3" /> Notifications are per user and tenant-scoped; another user cannot read this inbox.
      </p>
    </div>
  );
}
