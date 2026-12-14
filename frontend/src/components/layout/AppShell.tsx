import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  BadgeCheck,
  Bell,
  BookOpen,
  Building2,
  CheckCheck,
  CheckCircle2,
  ChevronDown,
  CreditCard,
  FlaskConical,
  Gauge,
  History,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu,
  Plus,
  RefreshCw,
  ScrollText,
  Settings as SettingsIcon,
  ShieldCheck,
  UserRound,
  Users,
  X,
  XCircle,
} from "lucide-react";
import { useAuth } from "../../lib/auth";
import { api, ApiError } from "../../lib/api";
import { cn, relativeTime } from "../../lib/format";
import { useNotificationStream } from "../../lib/stream";
import type { Notification } from "../../lib/types";
import { Badge, Button } from "../ui/primitives";
import { roleLabel } from "../domain";
import { AssistantDock } from "../AssistantDock";
import { NotificationPopup } from "../NotificationPopup";

interface NavItem {
  to: string;
  label: string;
  icon: React.ReactNode;
  permission?: string;
  end?: boolean;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

function navForRole(role?: string): NavGroup[] {
  const home: NavItem = { to: "/", label: "Dashboard", icon: <LayoutDashboard className="h-4 w-4" />, end: true };
  const newRequest: NavItem = {
    to: "/investigations/new",
    label: "Raise a request",
    icon: <Plus className="h-4 w-4" />,
    permission: "investigation:create",
  };
  const requests: NavItem = {
    to: "/incidents",
    label: role === "customer" ? "My requests" : role === "vendor" ? "Assigned work" : "All requests",
    icon: <History className="h-4 w-4" />,
    permission: "investigation:read",
  };
  const approvals: NavItem = {
    to: "/approvals",
    label: "Approval queue",
    icon: <ShieldCheck className="h-4 w-4" />,
    permission: "approval:read",
  };
  const knowledge: NavItem = {
    to: "/knowledge",
    label: "Knowledge base",
    icon: <BookOpen className="h-4 w-4" />,
    permission: "knowledge:read",
  };
  const notifications: NavItem = {
    to: "/notifications",
    label: "Notifications",
    icon: <Bell className="h-4 w-4" />,
    permission: "notification:read",
  };

  switch (role) {
    case "admin":
      return [
        { label: "Workspace", items: [home, newRequest, requests, approvals] },
        {
          label: "Administration",
          items: [
            { to: "/admin", label: "Users & roles", icon: <Users className="h-4 w-4" />, permission: "user:manage" },
            { to: "/billing", label: "Plan & usage", icon: <CreditCard className="h-4 w-4" />, permission: "billing:read" },
            { to: "/settings", label: "Organisation settings", icon: <SettingsIcon className="h-4 w-4" />, permission: "settings:read" },
          ],
        },
        {
          label: "Intelligence",
          items: [
            knowledge,
            { to: "/evaluation", label: "Evaluation lab", icon: <FlaskConical className="h-4 w-4" />, permission: "evaluation:read" },
            { to: "/audit", label: "Audit trail", icon: <ScrollText className="h-4 w-4" />, permission: "audit:read" },
          ],
        },
        { label: "Personal", items: [notifications] },
      ];
    case "responder":
      return [
        { label: "Operations", items: [home, newRequest, requests, approvals] },
        {
          label: "Intelligence",
          items: [
            knowledge,
            { to: "/evaluation", label: "Evaluation lab", icon: <FlaskConical className="h-4 w-4" />, permission: "evaluation:read" },
            { to: "/audit", label: "Audit trail", icon: <ScrollText className="h-4 w-4" />, permission: "audit:read" },
          ],
        },
        { label: "Personal", items: [notifications, { to: "/billing", label: "Plan & usage", icon: <CreditCard className="h-4 w-4" />, permission: "billing:read" }] },
      ];
    case "approver":
      return [
        { label: "Governance", items: [home, approvals] },
        {
          label: "Requests",
          items: [requests, { to: "/evaluation", label: "Evaluation lab", icon: <FlaskConical className="h-4 w-4" />, permission: "evaluation:read" }],
        },
        {
          label: "Oversight",
          items: [
            knowledge,
            { to: "/audit", label: "Audit trail", icon: <ScrollText className="h-4 w-4" />, permission: "audit:read" },
            { to: "/billing", label: "Plan & usage", icon: <CreditCard className="h-4 w-4" />, permission: "billing:read" },
          ],
        },
        { label: "Personal", items: [notifications] },
      ];
    case "vendor":
      return [
        { label: "Vendor portal", items: [home, requests] },
        { label: "Resources", items: [knowledge, notifications] },
      ];
    default:
      return [
        { label: "My workspace", items: [home, newRequest, requests] },
        { label: "Help & guidance", items: [knowledge] },
        { label: "Account", items: [notifications, { to: "/billing", label: "Plan & usage", icon: <CreditCard className="h-4 w-4" />, permission: "billing:read" }, { to: "/profile", label: "My profile", icon: <UserRound className="h-4 w-4" />, permission: "profile:read" }] },
      ];
  }
}

const ROLE_TONE: Record<string, string> = {
  admin: "bg-[#E4EFF9] text-[#2d5478]",
  approver: "bg-amber-400/15 text-amber-200",
  responder: "bg-emerald-400/15 text-emerald-200",
  customer: "bg-sky-400/15 text-sky-100",
  vendor: "bg-white/10 text-slate-200",
};

export function AppShell() {
  const { user, logout, has } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [userMenu, setUserMenu] = useState(false);
  const [health, setHealth] = useState<{ llm_configured: boolean; status: string } | null>(null);
  const [pending, setPending] = useState(0);
  const [unread, setUnread] = useState(0);
  const [notifOpen, setNotifOpen] = useState(false);
  const [recent, setRecent] = useState<Notification[]>([]);
  const [recentLoading, setRecentLoading] = useState(false);
  const [notifError, setNotifError] = useState<string | null>(null);
  const notifRef = useRef<HTMLDivElement | null>(null);

  const loadRecent = useCallback(async () => {
    setRecentLoading(true);
    setNotifError(null);
    try {
      setRecent(await api<Notification[]>("/notifications?limit=8"));
    } catch (err) {
      setNotifError(err instanceof ApiError ? err.message : "Unable to load notifications");
    } finally {
      setRecentLoading(false);
    }
  }, []);

  useNotificationStream({
    enabled: has("notification:read"),
    onNotification: (notification) => {
      setRecent((prev) => [notification, ...prev.filter((n) => n.id !== notification.id)].slice(0, 8));
      window.dispatchEvent(new CustomEvent("resolveiq:notification", { detail: notification }));
    },
    onUnread: (count) => setUnread(count),
  });

  useEffect(() => {
    if (!notifOpen) return;
    void loadRecent();
    const onPointerDown = (event: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(event.target as Node)) setNotifOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setNotifOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [notifOpen, loadRecent]);

  const markNotificationRead = async (notification: Notification) => {
    if (notification.read_at) return;
    try {
      await api(`/notifications/${notification.id}/read`, { method: "POST" });
      setRecent((prev) =>
        prev.map((row) => (row.id === notification.id ? { ...row, read_at: new Date().toISOString() } : row)),
      );
      setUnread((count) => Math.max(0, count - 1));
    } catch {
      /* the inbox page remains the authoritative view */
    }
  };

  const openNotification = async (notification: Notification) => {
    await markNotificationRead(notification);
    setNotifOpen(false);
    if (notification.link) navigate(notification.link);
  };

  const markAllNotifications = async () => {
    try {
      await api("/notifications/read-all", { method: "POST" });
      const now = new Date().toISOString();
      setRecent((prev) => prev.map((row) => ({ ...row, read_at: row.read_at ?? now })));
      setUnread(0);
    } catch (err) {
      setNotifError(err instanceof ApiError ? err.message : "Unable to mark notifications read");
    }
  };

  const groups = useMemo(() => {
    return navForRole(user?.role)
      .map((group) => ({ ...group, items: group.items.filter((item) => !item.permission || has(item.permission)) }))
      .filter((group) => group.items.length > 0);
  }, [user?.role, has]);

  const allItems = useMemo(() => groups.flatMap((group) => group.items), [groups]);

  useEffect(() => {
    setMobileOpen(false);
    setUserMenu(false);
    setNotifOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const h = await api<{ llm_configured: boolean; status: string }>("/health");
        if (!cancelled) setHealth(h);
        if (has("notification:read")) {
          const counts = await api<{ unread: number }>("/notifications/unread-count");
          if (!cancelled) setUnread(counts.unread);
        }
        if (has("approval:read")) {
          const list = await api<Array<{ id: string }>>("/approvals?status=pending&limit=50");
          if (!cancelled) setPending(list.length);
        }
      } catch {
        /* health is best-effort in the shell */
      }
    };
    void load();
    const timer = window.setInterval(load, 45_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [has, location.pathname]);

  useEffect(() => {
    const onUnread = (event: Event) => {
      const detail = (event as CustomEvent<{ unread?: number }>).detail;
      if (typeof detail?.unread === "number") setUnread(detail.unread);
    };
    window.addEventListener("resolveiq:unread", onUnread);
    return () => window.removeEventListener("resolveiq:unread", onUnread);
  }, []);

  const title =
    allItems.find((i) => (i.end ? location.pathname === i.to : location.pathname.startsWith(i.to)))?.label ?? "ResolveIQ";

  return (
    <div className="flex h-full min-h-screen bg-cloud">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[256px] flex-col bg-storm-deep text-slate-200 lg:flex">
        <SidebarContent groups={groups} pending={pending} health={health} unread={unread} />
      </aside>

      <AnimatePresence>
        {mobileOpen ? (
          <motion.div
            className="fixed inset-0 z-50 lg:hidden"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
          >
            <div className="absolute inset-0 bg-storm-deep/50" onClick={() => setMobileOpen(false)} />
            <motion.aside
              initial={{ x: -264 }}
              animate={{ x: 0 }}
              exit={{ x: -264 }}
              transition={{ type: "tween", duration: 0.2 }}
              className="relative flex h-full w-[264px] flex-col bg-storm-deep text-slate-200"
            >
              <button
                className="absolute right-3 top-3 rounded-md p-1.5 text-slate-400 hover:bg-white/10"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation"
              >
                <X className="h-4 w-4" />
              </button>
              <SidebarContent groups={groups} pending={pending} health={health} unread={unread} />
            </motion.aside>
          </motion.div>
        ) : null}
      </AnimatePresence>

      <div className="flex min-w-0 flex-1 flex-col lg:pl-[256px]">
        <header className="sticky top-0 z-30 border-b border-border bg-cloud/85 backdrop-blur">
          <div className="flex h-14 items-center justify-between gap-3 px-4 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <button
                className="rounded-md p-1.5 text-slate-500 hover:bg-ice lg:hidden"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation"
              >
                <Menu className="h-5 w-5" />
              </button>
              <div className="min-w-0">
                <h1 className="truncate text-[15px] font-semibold text-storm-deep">{title}</h1>
                <p className="hidden truncate text-[10.5px] text-slate-400 sm:block">{user?.org_name ?? "ResolveIQ"}</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {has("investigation:create") ? (
                <Button size="sm" onClick={() => navigate("/investigations/new")} className="hidden sm:inline-flex">
                  <Plus className="h-4 w-4" />
                  New request
                </Button>
              ) : null}

              {has("notification:read") ? (
                <div className="relative" ref={notifRef}>
                  <button
                    type="button"
                    onClick={() => setNotifOpen((open) => !open)}
                    className={cn(
                      "relative rounded-lg border p-2 transition-colors hover:bg-ice",
                      unread > 0
                        ? "border-amber-300 bg-amber-50 text-amber-700 shadow-[0_0_0_3px_rgba(251,191,36,0.16)]"
                        : "border-border bg-white text-slate-500 hover:text-storm",
                    )}
                    aria-label={unread > 0 ? `Notifications, ${unread} unread` : "Notifications"}
                    aria-haspopup="menu"
                    aria-expanded={notifOpen}
                  >
                    <Bell className="h-4 w-4" />
                    {unread > 0 ? (
                      <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-critical px-1 text-[9.5px] font-semibold text-white">
                        {unread > 99 ? "99+" : unread}
                      </span>
                    ) : null}
                  </button>

                  {notifOpen ? (
                    <div
                      className="absolute right-0 top-[calc(100%+8px)] z-50 w-[360px] max-w-[calc(100vw-24px)] overflow-hidden rounded-xl border border-border bg-white shadow-lift"
                      role="menu"
                      aria-label="Recent notifications"
                    >
                      <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
                        <div>
                          <p className="text-[12.5px] font-semibold text-storm-deep">Notifications</p>
                          <p className="text-[10.5px] text-slate-500">
                            {unread > 0 ? `${unread} unread` : "You are up to date"}
                          </p>
                        </div>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void markAllNotifications()}
                          disabled={unread === 0}
                        >
                          <CheckCheck className="h-3.5 w-3.5" /> Mark all read
                        </Button>
                      </div>

                      {notifError ? (
                        <p className="px-4 py-3 text-[11px] text-critical">{notifError}</p>
                      ) : recentLoading && recent.length === 0 ? (
                        <p className="px-4 py-6 text-center text-[11.5px] text-slate-400">Loading notifications…</p>
                      ) : recent.length === 0 ? (
                        <p className="px-4 py-6 text-center text-[11.5px] text-slate-400">No notifications yet.</p>
                      ) : (
                        <ul className="max-h-[380px] divide-y divide-border overflow-y-auto">
                          {recent.map((notification) => {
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
                                  role="menuitem"
                                  onClick={() => void openNotification(notification)}
                                  className={cn(
                                    "flex w-full items-start gap-2.5 px-4 py-3 text-left transition-colors hover:bg-ice/60",
                                    !notification.read_at && "bg-sky-pale/30",
                                  )}
                                >
                                  <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", tone)} />
                                  <span className="min-w-0 flex-1">
                                    <span className="flex items-center gap-1.5">
                                      <span
                                        className={cn(
                                          "truncate text-[12px]",
                                          notification.read_at ? "font-medium text-storm" : "font-semibold text-storm-deep",
                                        )}
                                      >
                                        {notification.title}
                                      </span>
                                      {!notification.read_at ? (
                                        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-steel" aria-label="Unread" />
                                      ) : null}
                                    </span>
                                    <span className="mt-0.5 block truncate text-[11px] leading-relaxed text-slate-500">
                                      {notification.body}
                                    </span>
                                    <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                                      {notification.request_id ? (
                                        <span className="mono">{notification.request_id}</span>
                                      ) : null}
                                      <span>{relativeTime(notification.created_at)}</span>
                                    </span>
                                  </span>
                                </button>
                              </li>
                            );
                          })}
                        </ul>
                      )}

                      <Link
                        to="/notifications"
                        onClick={() => setNotifOpen(false)}
                        className="flex items-center justify-center gap-1 border-t border-border px-4 py-2.5 text-[11.5px] font-medium text-steel-dark hover:bg-ice"
                      >
                        View notification history
                      </Link>
                    </div>
                  ) : null}
                </div>
              ) : null}

              <div className="relative">
                <button
                  onClick={() => setUserMenu((v) => !v)}
                  className="flex items-center gap-2 rounded-lg border border-border bg-white px-2 py-1.5 text-left transition-colors hover:bg-ice"
                  aria-haspopup="menu"
                  aria-expanded={userMenu}
                >
                  <span className="flex h-7 w-7 items-center justify-center rounded-full bg-storm text-[11px] font-semibold text-white">
                    {user?.name?.slice(0, 1) ?? "U"}
                  </span>
                  <span className="hidden sm:block">
                    <span className="block max-w-[150px] truncate text-[12.5px] font-medium leading-tight text-storm">
                      {user?.name}
                    </span>
                    <span className="block text-[10.5px] leading-tight text-slate-500">{roleLabel(user?.role)}</span>
                  </span>
                  <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                </button>
                <AnimatePresence>
                  {userMenu ? (
                    <motion.div
                      initial={{ opacity: 0, y: -4 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -4 }}
                      className="absolute right-0 mt-1.5 w-64 rounded-xl border border-border bg-white p-1.5 shadow-lift"
                      role="menu"
                    >
                      <div className="px-2.5 py-2">
                        <p className="truncate text-[12.5px] font-medium text-storm">{user?.name}</p>
                        <p className="truncate text-[11px] text-slate-500">{user?.email}</p>
                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          <Badge tone="sky">{roleLabel(user?.role)}</Badge>
                          {user?.is_demo ? <Badge tone="warning">demo</Badge> : null}
                        </div>
                        <p className="mt-1.5 flex items-center gap-1 truncate text-[10.5px] text-slate-400">
                          <Building2 className="h-3 w-3 shrink-0" /> {user?.org_name ?? "No organisation"}
                        </p>
                      </div>
                      <div className="my-1 h-px bg-border" />
                      <Link to="/profile" className="flex items-center gap-2 rounded-md px-2.5 py-2 text-[12.5px] text-storm hover:bg-ice" role="menuitem">
                        <UserRound className="h-3.5 w-3.5" /> My profile
                      </Link>
                      {has("settings:read") ? (
                        <Link to="/settings" className="flex items-center gap-2 rounded-md px-2.5 py-2 text-[12.5px] text-storm hover:bg-ice" role="menuitem">
                          <SettingsIcon className="h-3.5 w-3.5" /> Settings
                        </Link>
                      ) : null}
                      {has("user:manage") ? (
                        <Link to="/admin" className="flex items-center gap-2 rounded-md px-2.5 py-2 text-[12.5px] text-storm hover:bg-ice" role="menuitem">
                          <Users className="h-3.5 w-3.5" /> Organisation console
                        </Link>
                      ) : null}
                      <button
                        onClick={async () => {
                          await logout();
                          navigate("/login");
                        }}
                        className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-[12.5px] text-critical hover:bg-red-50"
                        role="menuitem"
                      >
                        <LogOut className="h-3.5 w-3.5" /> Sign out
                      </button>
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </div>
            </div>
          </div>
        </header>

        <main className="min-w-0 flex-1 px-4 py-5 sm:px-6 sm:py-6">
          <Outlet />
        </main>
        <AssistantDock />
        <NotificationPopup />
      </div>
    </div>
  );
}

function SidebarContent({
  groups,
  pending,
  health,
  unread,
}: {
  groups: NavGroup[];
  pending: number;
  health: { llm_configured: boolean; status: string } | null;
  unread: number;
}) {
  const { user } = useAuth();
  return (
    <>
      <div className="flex h-14 items-center gap-2.5 border-b border-white/10 px-5">
        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-steel/20 text-steel">
          <Activity className="h-4.5 w-4.5" />
        </span>
        <div>
          <p className="text-[15px] font-semibold leading-none tracking-tight text-white">ResolveIQ</p>
          <p className="mt-1 text-[9.5px] uppercase tracking-[0.14em] text-slate-400">Agentic incident ops</p>
        </div>
      </div>

      <div className="border-b border-white/10 px-5 py-3">
        <p className="truncate text-[11.5px] font-medium text-slate-200">{user?.name}</p>
        <div className="mt-1 flex items-center gap-1.5">
          <span className={cn("rounded px-1.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wide", ROLE_TONE[user?.role ?? ""] ?? "bg-white/10 text-slate-200")}>
            {roleLabel(user?.role)}
          </span>
          {user?.is_demo ? <span className="rounded bg-amber-400/15 px-1.5 py-0.5 text-[9.5px] font-semibold uppercase text-amber-200">demo</span> : null}
        </div>
        <p className="mt-1 truncate text-[10px] text-slate-400">{user?.org_name ?? "No organisation"}</p>
      </div>

      <nav className="flex-1 space-y-4 overflow-y-auto px-3 py-4">
        {groups.map((group) => (
          <div key={group.label}>
            <p className="px-2.5 pb-1 text-[9.5px] font-semibold uppercase tracking-[0.14em] text-slate-500">{group.label}</p>
            <div className="space-y-0.5">
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    cn(
                      "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition-colors",
                      isActive ? "bg-white/[0.09] text-white shadow-inset" : "text-slate-300 hover:bg-white/[0.05] hover:text-white",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <span className={cn("transition-colors", isActive ? "text-steel" : "text-slate-400 group-hover:text-steel")}>
                        {item.icon}
                      </span>
                      <span className="flex-1">{item.label}</span>
                      {item.to === "/approvals" && pending > 0 ? (
                        <span className="rounded-full bg-amber-400/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">{pending}</span>
                      ) : null}
                      {item.to === "/notifications" && unread > 0 ? (
                        <span className="rounded-full bg-critical/20 px-1.5 py-0.5 text-[10px] font-semibold text-red-200">{unread}</span>
                      ) : null}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-white/10 p-3">
        <div className="rounded-lg bg-white/[0.04] p-3">
          <div className="flex items-center gap-2">
            <span className={cn("h-1.5 w-1.5 rounded-full", health?.llm_configured ? "bg-emerald-400" : "bg-amber-400")} />
            <p className="text-[10.5px] font-semibold uppercase tracking-wide text-slate-300">
              {health?.llm_configured ? "Live model mode" : "Deterministic mode"}
            </p>
          </div>
          <p className="mt-1 text-[10.5px] leading-relaxed text-slate-400">
            {health?.llm_configured
              ? "Gemini reasoning enabled. All write actions still require human approval."
              : "Rules engine active — every output is labelled deterministic."}
          </p>
        </div>
        <div className="mt-2 flex items-center justify-between gap-2 px-1">
          <span className="flex items-center gap-1.5 text-[10.5px] text-slate-400">
            <BadgeCheck className="h-3.5 w-3.5 text-steel" /> v6.1.4 · audit on
          </span>
          <span className="flex items-center gap-1 text-[10.5px] text-slate-400">
            <ListChecks className="h-3.5 w-3.5 text-steel" /> tenant scoped
          </span>
        </div>
      </div>
    </>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
      <div className="min-w-0">
        {eyebrow ? <p className="label mb-1">{eyebrow}</p> : null}
        <h2 className="text-xl font-semibold tracking-tight text-storm-deep sm:text-[22px]">{title}</h2>
        {description ? <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-slate-500">{description}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function GaugeIcon() {
  return <Gauge className="h-4 w-4" />;
}

/** Kept for callers that render vendor-tinted chrome. */
export function toneForRole(role?: string) {
  return ROLE_TONE[role ?? ""] ?? ROLE_TONE.vendor;
}
