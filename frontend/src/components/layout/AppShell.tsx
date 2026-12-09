import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  BadgeCheck,
  BookOpen,
  ChevronDown,
  FlaskConical,
  Gauge,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Plus,
  ScrollText,
  Settings as SettingsIcon,
  ShieldCheck,
  X,
} from "lucide-react";
import { useAuth } from "../../lib/auth";
import { api } from "../../lib/api";
import { cn, titleCase } from "../../lib/format";
import { Badge, Button } from "../ui/primitives";

interface NavItem {
  to: string;
  label: string;
  icon: React.ReactNode;
  permission?: string;
  end?: boolean;
}

const NAV: NavItem[] = [
  { to: "/", label: "Command Center", icon: <LayoutDashboard className="h-4 w-4" />, end: true },
  { to: "/investigations/new", label: "New Investigation", icon: <Plus className="h-4 w-4" />, permission: "investigation:create" },
  { to: "/approvals", label: "Approval Center", icon: <ShieldCheck className="h-4 w-4" />, permission: "approval:read" },
  { to: "/incidents", label: "Incident History", icon: <History className="h-4 w-4" />, permission: "investigation:read" },
  { to: "/knowledge", label: "Knowledge Base", icon: <BookOpen className="h-4 w-4" />, permission: "knowledge:read" },
  { to: "/evaluation", label: "Evaluation Lab", icon: <FlaskConical className="h-4 w-4" />, permission: "evaluation:read" },
  { to: "/audit", label: "Audit Logs", icon: <ScrollText className="h-4 w-4" />, permission: "audit:read" },
  { to: "/settings", label: "Settings", icon: <SettingsIcon className="h-4 w-4" />, permission: "settings:read" },
];

const ROLE_TONE: Record<string, string> = {
  admin: "bg-[#E4EFF9] text-[#2d5478]",
  approver: "bg-amber-400/15 text-amber-200",
  responder: "bg-emerald-400/15 text-emerald-200",
  requester: "bg-sky-400/15 text-sky-100",
  viewer: "bg-white/10 text-slate-200",
};

export function AppShell() {
  const { user, logout, has } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [userMenu, setUserMenu] = useState(false);
  const [health, setHealth] = useState<{ llm_configured: boolean; status: string } | null>(null);
  const [pending, setPending] = useState(0);

  useEffect(() => {
    setMobileOpen(false);
    setUserMenu(false);
  }, [location.pathname]);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const h = await api<{ llm_configured: boolean; status: string }>("/health");
        if (!cancelled) setHealth(h);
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

  const visible = NAV.filter((item) => !item.permission || has(item.permission));
  const title = visible.find((i) => (i.end ? location.pathname === i.to : location.pathname.startsWith(i.to)))?.label ?? "ResolveIQ";

  return (
    <div className="flex h-full min-h-screen bg-cloud">
      {/* Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[248px] flex-col bg-storm-deep text-slate-200 lg:flex">
        <SidebarContent visible={visible} pending={pending} health={health} />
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
              initial={{ x: -260 }}
              animate={{ x: 0 }}
              exit={{ x: -260 }}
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
              <SidebarContent visible={visible} pending={pending} health={health} />
            </motion.aside>
          </motion.div>
        ) : null}
      </AnimatePresence>

      <div className="flex min-w-0 flex-1 flex-col lg:pl-[248px]">
        {/* Top bar */}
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
              <h1 className="truncate text-[15px] font-semibold text-storm-deep">{title}</h1>
            </div>
            <div className="flex items-center gap-2">
              {has("investigation:create") ? (
                <Button size="sm" onClick={() => navigate("/investigations/new")} className="hidden sm:inline-flex">
                  <Plus className="h-4 w-4" />
                  New investigation
                </Button>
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
                    <span className="block text-[10.5px] capitalize leading-tight text-slate-500">{user?.role}</span>
                  </span>
                  <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                </button>
                <AnimatePresence>
                  {userMenu ? (
                    <motion.div
                      initial={{ opacity: 0, y: -4 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -4 }}
                      className="absolute right-0 mt-1.5 w-60 rounded-xl border border-border bg-white p-1.5 shadow-lift"
                      role="menu"
                    >
                      <div className="px-2.5 py-2">
                        <p className="truncate text-[12.5px] font-medium text-storm">{user?.email}</p>
                        <p className="mt-0.5 text-[11px] text-slate-500">Role: {titleCase(user?.role)}</p>
                      </div>
                      <div className="my-1 h-px bg-border" />
                      <Link to="/settings" className="flex items-center gap-2 rounded-md px-2.5 py-2 text-[12.5px] text-storm hover:bg-ice">
                        <SettingsIcon className="h-3.5 w-3.5" /> Settings
                      </Link>
                      <button
                        onClick={() => {
                          logout();
                          navigate("/login");
                        }}
                        className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-[12.5px] text-critical hover:bg-red-50"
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
      </div>
    </div>
  );
}

function SidebarContent({
  visible,
  pending,
  health,
}: {
  visible: NavItem[];
  pending: number;
  health: { llm_configured: boolean; status: string } | null;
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

      <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-4">
        {visible.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              cn(
                "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition-colors",
                isActive
                  ? "bg-white/[0.09] text-white shadow-inset"
                  : "text-slate-300 hover:bg-white/[0.05] hover:text-white",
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
                  <span className="rounded-full bg-amber-400/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
                    {pending}
                  </span>
                ) : null}
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-white/10 p-3">
        <div className="rounded-lg bg-white/[0.04] p-3">
          <div className="flex items-center gap-2">
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                health?.llm_configured ? "bg-emerald-400" : "bg-amber-400",
              )}
            />
            <p className="text-[10.5px] font-semibold uppercase tracking-wide text-slate-300">
              {health?.llm_configured ? "Live model mode" : "Deterministic mode"}
            </p>
          </div>
          <p className="mt-1 text-[10.5px] leading-relaxed text-slate-400">
            {health?.llm_configured
              ? "Gemini reasoning enabled. All actions still require human approval."
              : "No Gemini key configured â€” outputs are labelled deterministic fallback."}
          </p>
        </div>
        <div className="mt-2 flex items-center gap-2 px-1">
          <BadgeCheck className="h-3.5 w-3.5 text-steel" />
          <span className="text-[10.5px] text-slate-400">v1.0 Â· audit logging on</span>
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

export function toneForRole(role?: string) {
  return ROLE_TONE[role ?? ""] ?? ROLE_TONE.viewer;
}
