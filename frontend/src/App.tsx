import { CaseDetail } from "./pages/cases/CaseDetail";
import { Cases } from "./pages/cases/Cases";
import { NewCase } from "./pages/cases/NewCase";
import { Navigate, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { lazy, Suspense } from "react";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ErrorAlert, ToastProvider } from "./components/Feedback";
import { Shell } from "./layouts/Shell";
import { Account } from "./pages/account/Account";
import { AlarmDetail } from "./pages/alarms/Detail";
import { AnalysisPage } from "./pages/alarms/analysis/AnalysisPage";
import { AlarmRelationsPage } from "./pages/relations/AlarmRelationsPage";
import { CaseRelationsPage } from "./pages/relations/CaseRelationsPage";
import { AlarmQueue } from "./pages/alarms/Queue";
import { alarmQueueUrl } from "./pages/alarms/queueState";
import { ConnectorEditor } from "./pages/connectors/Editor";
import { Audit } from "./pages/Audit";
import { Organizations } from "./pages/organizations/List";
import { OrganizationPage } from "./pages/organizations/Page";
import { ConnectorRedirect } from "./pages/connectors/Redirect";
import { SystemStatus } from "./pages/status/SystemStatus";
import { PlatformStatus } from "./pages/status/PlatformStatus";
import { PlatformAi } from "./pages/ai/PlatformAi";
import { PlatformIntegrations } from "./pages/integrations/PlatformIntegrations";
import { SuperAdmins, Tenants } from "./pages/Platform";
import { TenantSettingsPage } from "./pages/Settings";
import { SignIn } from "./pages/SignIn";
import { TokenPassword } from "./pages/TokenPassword";
import { Users } from "./pages/Users";

// The guide is text only its readers need: loaded when opened.
const Help = lazy(() => import("./pages/Help").then((m) => ({ default: m.Help })));

/* The start page. The alarm queue as the user last left it (view, sort, filters), else the Open view; a sign-in
   after the session ended on a page stays on that page (the address is kept while signed out). */
function Home() {
  const { can, me } = useAuth();
  if (can("platform.manage")) return <Navigate to="/platform/tenants" replace />;
  if (can("alarm.read")) return <Navigate to={alarmQueueUrl(me?.alarm_queue_state ?? null, can("ai.use"))} replace />;
  if (can("organization.read")) return <Navigate to="/organizations" replace />;
  return <Navigate to="/account" replace />;
}

function Guard({ perm, children }: { perm: string | string[]; children: JSX.Element }) {
  const { can } = useAuth();
  const { t } = useTranslation();
  const ok = (Array.isArray(perm) ? perm : [perm]).some(can);
  return ok ? children : <div className="alert error">{t("errors.forbidden")}</div>;
}

function Routed() {
  const { me, loading, error } = useAuth();
  const { t } = useTranslation();
  if (error) return <div className="auth-page"><ErrorAlert error={error} /></div>; // asked again until the server answers
  if (loading) return <div className="auth-page muted">{t("common.loading")}</div>;
  return (
    <Routes>
      <Route path="/invite" element={<TokenPassword mode="invite" />} />
      <Route path="/reset-password" element={<TokenPassword mode="reset" />} />
      {!me ? (
        <Route path="*" element={<SignIn />} />
      ) : (<>
        <Route path="/help" element={<ErrorBoundary><Suspense fallback={<div className="auth-page muted">{t("common.loading")}</div>}>
          <Help />
        </Suspense></ErrorBoundary>} />
        <Route element={<Shell key={me.id} />}>
          <Route index element={<Home />} />
          <Route path="/platform/tenants" element={<Guard perm="platform.manage"><Tenants /></Guard>} />
          <Route path="/platform/admins" element={<Guard perm="platform.manage"><SuperAdmins /></Guard>} />
          <Route path="/platform/ai" element={<Guard perm="platform.manage"><PlatformAi /></Guard>} />
          <Route path="/platform/integrations" element={<Guard perm="platform.manage"><PlatformIntegrations /></Guard>} />
          <Route path="/platform/status" element={<Guard perm="platform.manage"><PlatformStatus /></Guard>} />
          {/* Before 0.6: the review queues are views of the alarm queue; detection tuning will be a report. */}
          <Route path="/review" element={<Navigate to="/alarms?view=awaiting" replace />} />
          <Route path="/alarms" element={<Guard perm="alarm.read"><AlarmQueue /></Guard>} />
          <Route path="/alarms/:id" element={<Guard perm="alarm.read"><AlarmDetail /></Guard>} />
          <Route path="/alarms/:id/relations" element={<Guard perm="alarm.read"><AlarmRelationsPage /></Guard>} />
          <Route path="/alarms/:id/analysis" element={<Guard perm="ai.use"><AnalysisPage /></Guard>} />
          <Route path="/cases" element={<Guard perm="alarm.read"><Cases /></Guard>} />
          <Route path="/cases/new" element={<Guard perm="alarm.handle"><NewCase /></Guard>} />
          <Route path="/cases/:id" element={<Guard perm="alarm.read"><CaseDetail /></Guard>} />
          <Route path="/cases/:id/relations" element={<Guard perm="alarm.read"><CaseRelationsPage /></Guard>} />
          <Route path="/tuning" element={<Navigate to="/alarms" replace />} />
          <Route path="/status" element={<Guard perm="connector.read"><SystemStatus /></Guard>} />
          <Route path="/connectors" element={<Navigate to="/status" replace />} />
          <Route path="/connectors/:id" element={<Guard perm="connector.read"><ConnectorRedirect /></Guard>} />
          <Route path="/organizations" element={<Guard perm="organization.read"><Organizations /></Guard>} />
          <Route path="/organizations/:id" element={<Guard perm="organization.read"><OrganizationPage /></Guard>} />
          <Route path="/organizations/:orgId/sources/:id" element={<Guard perm="connector.read"><ConnectorEditor /></Guard>} />
          <Route path="/users" element={<Guard perm="user.read"><Users /></Guard>} />
          <Route path="/settings" element={<Guard perm="settings.manage"><TenantSettingsPage /></Guard>} />
          <Route path="/audit" element={<Guard perm={["audit.read", "platform.audit.read"]}><Audit /></Guard>} />
          <Route path="/account" element={<Account />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </>)}
    </Routes>
  );
}

export function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <Routed />
      </AuthProvider>
    </ToastProvider>
  );
}
