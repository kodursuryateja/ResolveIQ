import { Suspense, lazy } from "react";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { Activity } from "lucide-react";
import { useAuth } from "./lib/auth";
import { AppShell } from "./components/layout/AppShell";
import { Button, Card, Spinner } from "./components/ui/primitives";

const LoginPage = lazy(() => import("./pages/Login").then((m) => ({ default: m.LoginPage })));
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

function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] items-center justify-center">
      <Card className="max-w-md p-8 text-center">
        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">404</p>
        <h2 className="mt-1 text-lg font-semibold text-storm-deep">This view does not exist</h2>
        <p className="mt-1 text-[12.5px] leading-relaxed text-slate-500">
          The page may have moved, or the link may be outdated. Return to the command center to continue.
        </p>
        <a href="/" className="mt-4 inline-block">
          <Button size="sm">Back to command center</Button>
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
          <Route index element={<CommandCenterPage />} />
          <Route path="investigations/new" element={<NewInvestigationPage />} />
          <Route path="investigations/:id" element={<InvestigationWorkspacePage />} />
          <Route path="approvals" element={<ApprovalCenterPage />} />
          <Route path="incidents" element={<IncidentHistoryPage />} />
          <Route path="knowledge" element={<KnowledgeBasePage />} />
          <Route path="evaluation" element={<EvaluationLabPage />} />
          <Route path="evaluations" element={<EvaluationLabPage />} />
          <Route path="audit" element={<AuditLogsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
      </Routes>
    </Suspense>
  );
}
