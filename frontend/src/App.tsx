import { Navigate, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { ToastProvider } from "./components/Feedback";
import { Shell } from "./layouts/Shell";
import { Account } from "./pages/Account";
import { AlarmDetail } from "./pages/alarms/Detail";
import { AlarmQueue } from "./pages/alarms/Queue";
import { ConnectorEditor } from "./pages/connectors/Editor";
import { ConnectorList } from "./pages/connectors/List";
import { Audit } from "./pages/Audit";
import { Organizations } from "./pages/Organizations";
import { SuperAdmins, Tenants } from "./pages/Platform";
import { TenantSettingsPage } from "./pages/Settings";
import { SignIn } from "./pages/SignIn";
import { TokenPassword } from "./pages/TokenPassword";
import { Users } from "./pages/Users";

function Home() {
  const { can } = useAuth();
  if (can("platform.manage")) return <Navigate to="/platform/tenants" replace />;
  if (can("alarm.read")) return <Navigate to="/alarms" replace />;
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
  const { me, loading } = useAuth();
  const { t } = useTranslation();
  if (loading) return <div className="auth-page muted">{t("common.loading")}</div>;
  return (
    <Routes>
      <Route path="/invite" element={<TokenPassword mode="invite" />} />
      <Route path="/reset-password" element={<TokenPassword mode="reset" />} />
      {!me ? (
        <Route path="*" element={<SignIn />} />
      ) : (
        <Route element={<Shell />}>
          <Route index element={<Home />} />
          <Route path="/platform/tenants" element={<Guard perm="platform.manage"><Tenants /></Guard>} />
          <Route path="/platform/admins" element={<Guard perm="platform.manage"><SuperAdmins /></Guard>} />
          <Route path="/alarms" element={<Guard perm="alarm.read"><AlarmQueue /></Guard>} />
          <Route path="/alarms/:id" element={<Guard perm="alarm.read"><AlarmDetail /></Guard>} />
          <Route path="/connectors" element={<Guard perm="connector.read"><ConnectorList /></Guard>} />
          <Route path="/connectors/:id" element={<Guard perm="connector.read"><ConnectorEditor /></Guard>} />
          <Route path="/organizations" element={<Guard perm="organization.read"><Organizations /></Guard>} />
          <Route path="/users" element={<Guard perm="user.read"><Users /></Guard>} />
          <Route path="/settings" element={<Guard perm="settings.manage"><TenantSettingsPage /></Guard>} />
          <Route path="/audit" element={<Guard perm={["audit.read", "platform.audit.read"]}><Audit /></Guard>} />
          <Route path="/account" element={<Account />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      )}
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
