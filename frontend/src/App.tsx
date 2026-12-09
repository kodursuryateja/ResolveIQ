import { Suspense, lazy } from "react";
import { Link, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { Activity, ShieldAlert } from "lucide-react";
import { useAuth } from "./lib/auth";
import { AppShell } from "./components/layout/AppShell";
import { Button, Card, Spinner } from "./components/ui/primitives";

const LoginPage = lazy(() => import("./pages/Login").then((m) => ({ default: m.LoginPage })));
const DashboardPage = lazy(() => import("./pages/Dashboard").then((m) => ({ default: m.DashboardPage })));
const CommandCenterPage = lazy(() => import("./pages/CommandCenter").then((m) => ({ default: m.CommandCenterPage })));
const NewInvestigationPage = lazy(() =>
  import("./pages/NewInvestigation").then((m) => ({ default: m.NewInvestigationPage })),
);
const InvestigationWorkspacePage = lazy(() =>
  import("./pages/InvestigationWorkspace").then((m) => ({ default: m.InvestigationWorkspacePage })),
);
const ApprovalCenterPage = lazy(() =>
  import("./pages/ApprovalCenter").then((m) => ({ default: m.ApprovalCenterPage })),
);
const IncidentHistoryPage = lazy(() =>
  import("./pages/IncidentHistory").then((m) => ({ default: m.IncidentHistoryPage })),
);
const KnowledgeBasePage = lazy(() =>
  import("./pages/KnowledgeBase").then((m) => ({ default: m.KnowledgeBasePage })),
);
const EvaluationLabPage = lazy(() =>
  import("./pages/EvaluationLab").then((m) => ({ default: m.EvaluationLabPage })),
);
const AuditLogsPage = lazy(() => import("./pages/AuditLogs").then((m) => ({ default: m.AuditLogsPage })));
const SettingsPage = lazy(() => import("./pages/Settings").then((m) => ({ default: m.SettingsPage })));
const NotificationsPage = lazy(() => import("./pages/Notifications").then((m) => ({ default: m.NotificationsPage })));
const ProfilePage = lazy(() => import("./pages/Profile").then((m) => ({ default: m.ProfilePage })));
const AdminConsolePage = lazy(() => import("./pages/AdminConsole").then((m) => ({ default: m.AdminConsolePage })));
const BillingPage = lazy(() => import("./pages/Billing").then((m) => ({ default: m.BillingPage })));

function RouteFallback() {
  return (
    <div className="flex min-h-[40vh] items-center justify-center gap-2 text-[12px] text-slate-500">
      <Spinner /> Loading view…
    </div>
  );
}

function ProtectedRoute() {
  const { session, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-cloud">
        <div className="flex items-center gap-2.5 text-slate-500">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-storm text-white">
            <Activity className="h-4 w-4 animate-pulse" />
          </span>
          <span className="text-[13px] font-medium">Restoring your session…</span>
        </div>
      </div>
    );
  }

  if (!session) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet />;
}

/** Frontend guards are a convenience only — every route is also enforced by the API. */
function RequirePermission({ permission, children }: { permission: string; children: React.ReactNode }) {
  const { has, user } = useAuth();
  if (has(permission)) return <>{children}</>;
  return (
    <div className="flex min-h-[55vh] items-center justify-center">
      <Card className="max-w-md p-8 text-center">
        <span className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-red-50 text-critical">
          <ShieldAlert className="h-5 w-5" />
        </span>
        <h2 className="mt-3 text-lg font-semibold text-storm-deep">Not available to your role</h2>
        <p className="mt-1 text-[12.5px] leading-relaxed text-slate-500">
          Your {user?.role ?? "account"} role does not include this permission. The server refuses the same request even
          if this page is reached directly.
        </p>
        <Link to="/" className="mt-4 inline-block">
          <Button size="sm">Back to my dashboard</Button>
        </Link>
      </Card>
    </div>
  );
}

function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] items-center justify-center">
      <Card className="max-w-md p-8 text-center">
        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">404</p>
        <h2 className="mt-1 text-lg font-semibold text-storm-deep">This view does not exist</h2>
        <p className="mt-1 text-[12.5px] leading-relaxed text-slate-500">
          The page may have moved, or the link may be outdated. Return to your dashboard to continue.
        </p>
        <a href="/" className="mt-4 inline-block">
          <Button size="sm">Back to dashboard</Button>
        </a>
      </Card>
    </div>
  );
}

export function App() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route index element={<DashboardPage />} />
            <Route path="command-center" element={<CommandCenterPage />} />
            <Route path="investigations/new" element={<NewInvestigationPage />} />
            <Route path="investigations/:id" element={<InvestigationWorkspacePage />} />
            <Route path="approvals" element={<ApprovalCenterPage />} />
            <Route path="incidents" element={<IncidentHistoryPage />} />
            <Route path="knowledge" element={<KnowledgeBasePage />} />
            <Route path="evaluation" element={<EvaluationLabPage />} />
            <Route path="evaluations" element={<EvaluationLabPage />} />
            <Route
              path="audit"
              element={
                <RequirePermission permission="audit:read">
                  <AuditLogsPage />
                </RequirePermission>
              }
            />
            <Route
              path="settings"
              element={
                <RequirePermission permission="settings:read">
                  <SettingsPage />
                </RequirePermission>
              }
            />
            <Route path="notifications" element={<NotificationsPage />} />
            <Route path="profile" element={<ProfilePage />} />
            <Route
              path="admin"
              element={
                <RequirePermission permission="user:manage">
                  <AdminConsolePage />
                </RequirePermission>
              }
            />
            <Route
              path="billing"
              element={
                <RequirePermission permission="billing:read">
                  <BillingPage />
                </RequirePermission>
              }
            />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
