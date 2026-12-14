import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  Bell,
  CheckCheck,
  CheckCircle2,
  Inbox,
  RefreshCw,
  X,
  XCircle,
} from "lucide-react";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { cn, relativeTime } from "../lib/format";
import type { Notification } from "../lib/types";
import { roleLabel } from "./domain";
import { Badge, Button } from "./ui/primitives";

/**
 * Surfaces this account's unread notifications the moment the workspace loads
 * after sign-in. The backend already scopes every row to `user_id`, so the
 * pop-up can only ever show the signed-in user's own inbox. Dismissing is
 * remembered for the browser session; the live toast below keeps new arrivals
 * visible without blocking the page.
 */
const DISMISS_PREFIX = "resolveiq.notifications.dismissed.";
const TOAST_MS = 10_000;

export function NotificationPopup() {
  const { user, has } = useAuth();
  const navigate = useNavigate();
  const canRead = has("notification:read");
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<Notification[]>([]);
  const [count, setCount] = useState(0);
  const [toast, setToast] = useState<Notification | null>(null);
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const toastTimer = useRef<number | null>(null);

  const dismiss = useCallback(() => {
    setOpen(false);
    if (user?.id) {
      try {
        sessionStorage.setItem(DISMISS_PREFIX + user.id, "1");
      } catch {
        /* private mode: the pop-up may re-appear on the next load */
      }
    }
  }, [user?.id]);

  // Load the caller's unread rows once per sign-in. A browser-session mark stops
  // the same pop-up re-opening on every route change or reload in this tab.
  useEffect(() => {
    if (!user || !canRead) return;
    let dismissed = false;
    try {
      dismissed = sessionStorage.getItem(DISMISS_PREFIX + user.id) === "1";
    } catch {
      /* treat an unreadable session store as "not dismissed" */
    }
    if (dismissed) return;

    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setError(null);
      let unreadCount = 0;
      try {
        const [rows, unread] = await Promise.all([
          api<Notification[]>("/notifications?unread_only=true&limit=6"),
          api<{ unread: number }>("/notifications/unread-count"),
        ]);
        unreadCount = unread.unread;
        if (cancelled) return;
        setItems(rows);
        setCount(unread.unread);
        if (unread.unread > 0) setOpen(true);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : "Unable to load your notifications");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
          // Observable completion signal so the shell (and end-to-end tests) can
          // tell that this sign-in's unread check has finished.
          window.dispatchEvent(
            new CustomEvent("resolveiq:notifications-ready", { detail: { unread: unreadCount } }),
          );
        }
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [user, canRead]);

  // Focus and scroll safety while the dialog is open; Escape always dismisses.
  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") dismiss();
    };
    document.addEventListener("keydown", onKeyDown);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
    };
  }, [open, dismiss]);

  // Live arrivals while signed in: a non-blocking toast, never a second modal.
  useEffect(() => {
    if (!user || !canRead) return;
    const onNotification = (event: Event) => {
      const notification = (event as CustomEvent<Notification>).detail;
      if (!notification || notification.read_at) return;
      setToast(notification);
      if (toastTimer.current) window.clearTimeout(toastTimer.current);
      toastTimer.current = window.setTimeout(() => setToast(null), TOAST_MS);
    };
    window.addEventListener("resolveiq:notification", onNotification);
    return () => {
      window.removeEventListener("resolveiq:notification", onNotification);
      if (toastTimer.current) window.clearTimeout(toastTimer.current);
    };
  }, [user, canRead]);

  const publishUnread = (next: number) => {
    setCount(next);
    window.dispatchEvent(new CustomEvent("resolveiq:unread", { detail: { unread: next } }));
  };

  const openNotification = async (notification: Notification) => {
    const wasUnread = !notification.read_at;
    if (wasUnread) {
      try {
        await api(`/notifications/${notification.id}/read`, { method: "POST" });
      } catch {
        /* opening the linked record still re-checks authorization */
      }
    }
    setItems((prev) => prev.filter((row) => row.id !== notification.id));
    if (wasUnread) publishUnread(Math.max(0, count - 1));
    dismiss();
    if (notification.link) navigate(notification.link);
  };

  const markAll = async () => {
    setBusy(true);
    setError(null);
    try {
      await api("/notifications/read-all", { method: "POST" });
      setItems([]);
      publishUnread(0);
      setToast(null);
      dismiss();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to mark notifications read");
    } finally {
      setBusy(false);
    }
  };

  const openInbox = () => {
    dismiss();
    navigate("/notifications");
  };

  if (!user || !canRead) return null;

  const heading =
    count === 0
      ? "You are all caught up"
      : count === 1
        ? "1 notification needs your attention"
        : `${count} notifications need your attention`;

  return (
    <>
      {toast && !open ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-4 left-4 z-[75] w-[min(360px,calc(100vw-2rem))] overflow-hidden rounded-xl border border-amber-200 bg-white shadow-lift"
        >
          <div className="flex items-start gap-2.5 px-3.5 py-3">
            <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-amber-100 text-amber-700">
              <Bell className="h-3.5 w-3.5" />
            </span>
            <button
              type="button"
              onClick={() => void openNotification(toast)}
              className="min-w-0 flex-1 text-left"
            >
              <span className="block text-[12px] font-semibold text-storm-deep">{toast.title}</span>
              <span className="mt-0.5 block line-clamp-2 text-[11px] leading-relaxed text-slate-600">
                {toast.body}
              </span>
              <span className="mt-1 block text-[10px] text-slate-400">{relativeTime(toast.created_at)}</span>
            </button>
            <button
              type="button"
              onClick={() => setToast(null)}
              aria-label="Dismiss notification"
              className="rounded-md p-1 text-slate-400 hover:bg-ice hover:text-storm"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      ) : null}

      {open ? (
        <div
          className="fixed inset-0 z-[80] flex items-start justify-center overflow-y-auto bg-storm-deep/45 p-4 pt-[7vh] backdrop-blur-[1px]"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) dismiss();
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="notification-popup-title"
            aria-describedby="notification-popup-description"
            className="w-full max-w-lg overflow-hidden rounded-2xl border border-border bg-white shadow-lift"
          >
            <div className="flex items-start gap-3 border-b border-border bg-amber-50/60 px-5 py-4">
              <span className="relative mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-amber-100 text-amber-700">
                <span className="absolute inset-0 animate-ping rounded-full bg-amber-200/70" aria-hidden />
                <Bell className="relative h-5 w-5" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-amber-700">
                  {user.name} · {roleLabel(user.role)}
                </p>
                <h2 id="notification-popup-title" className="mt-0.5 text-[16px] font-semibold text-storm-deep">
                  {heading}
                </h2>
                <p id="notification-popup-description" className="mt-0.5 text-[11.5px] leading-relaxed text-slate-600">
                  These are the unread updates for your account. Opening one marks it read; nothing is
                  approved or executed by reading.
                </p>
              </div>
              <button
                ref={closeRef}
                type="button"
                onClick={dismiss}
                aria-label="Dismiss notifications"
                className="rounded-md p-1.5 text-slate-400 hover:bg-white/70 hover:text-storm"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {error ? (
              <p className="border-b border-border px-5 py-3 text-[11.5px] text-critical">{error}</p>
            ) : null}

            {loading ? (
              <p className="px-5 py-8 text-center text-[12px] text-slate-400">Loading your notifications…</p>
            ) : items.length === 0 ? (
              <p className="px-5 py-8 text-center text-[12px] text-slate-400">
                No unread notifications right now.
              </p>
            ) : (
              <ul className="max-h-[46vh] divide-y divide-border overflow-y-auto">
                {items.map((notification) => {
                  const tone =
                    notification.decision === "approved"
                      ? "text-emerald-600"
                      : notification.decision === "rejected"
                        ? "text-critical"
                        : notification.decision === "changes_requested"
                          ? "text-amber-600"
                          : "text-steel-dark";
                  const Icon =
                    notification.decision === "approved"
                      ? CheckCircle2
                      : notification.decision === "rejected"
                        ? XCircle
                        : notification.decision === "changes_requested"
                          ? RefreshCw
                          : Bell;
                  return (
                    <li key={notification.id}>
                      <button
                        type="button"
                        onClick={() => void openNotification(notification)}
                        className="flex w-full items-start gap-3 px-5 py-3.5 text-left transition-colors hover:bg-ice/60"
                      >
                        <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", tone)} />
                        <span className="min-w-0 flex-1">
                          <span className="flex flex-wrap items-center gap-1.5">
                            <span className="text-[12.5px] font-semibold text-storm-deep">
                              {notification.title}
                            </span>
                            {notification.type === "approval_required" ? (
                              <Badge tone="warning">approval required</Badge>
                            ) : notification.decision ? (
                              <Badge tone="sky">{notification.decision.replace(/_/g, " ")}</Badge>
                            ) : null}
                          </span>
                          <span className="mt-0.5 block text-[11px] leading-relaxed text-slate-600">
                            {notification.body}
                          </span>
                          <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                            {notification.request_id ? <span className="mono">{notification.request_id}</span> : null}
                            <span>{relativeTime(notification.created_at)}</span>
                          </span>
                        </span>
                        <ArrowRight className="mt-1 h-3.5 w-3.5 shrink-0 text-slate-300" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border bg-cloud/70 px-5 py-3">
              <div className="flex items-center gap-1.5">
                <Button variant="ghost" size="sm" onClick={() => void markAll()} loading={busy} disabled={count === 0}>
                  <CheckCheck className="h-3.5 w-3.5" /> Mark all read
                </Button>
                <Button variant="ghost" size="sm" onClick={openInbox}>
                  <Inbox className="h-3.5 w-3.5" /> Open inbox
                </Button>
              </div>
              <Button variant="primary" size="sm" onClick={dismiss}>
                Got it
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
