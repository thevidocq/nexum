import { Navigate, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { ToastProvider } from "./components/Feedback";
import { Shell } from "./layouts/Shell";
import { Account } from "./pages/Account";
import { Audit } from "./pages/Audit";
import { Customers } from "./pages/Customers";
import { SuperAdmins, Tenants } from "./pages/Platform";
import { SignIn } from "./pages/SignIn";
import { TokenPassword } from "./pages/TokenPassword";
import { Users } from "./pages/Users";

function Home() {
  const { can } = useAuth();
  if (can("platform.manage")) return <Navigate to="/platform/tenants" replace />;
  if (can("customer.read")) return <Navigate to="/customers" replace />;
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
          <Route path="/customers" element={<Guard perm="customer.read"><Customers /></Guard>} />
          <Route path="/users" element={<Guard perm="user.read"><Users /></Guard>} />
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
