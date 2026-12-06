import { useQuery } from "@tanstack/react-query";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { useToast } from "../components/Feedback";
import { Icon, Wordmark } from "../components/Icon";
import { LANGUAGES, setLanguage } from "../i18n";

interface Item {
  to: string;
  icon: string;
  label: string;
  perm: string;
  badge?: number;
}

export function Shell() {
  const { t, i18n } = useTranslation();
  const { me, can, signOut, refresh } = useAuth();
  const toast = useToast();
  // The router's location (not window.location): Shell re-renders on navigation, so the error
  // boundary resets when the page changes and only then.
  const { pathname } = useLocation();
  const counts = useQuery({
    queryKey: ["alarm-counts"],
    queryFn: () => api.get<Record<string, number>>("/api/v1/alarms/counts"),
    enabled: can("alarm.read"),
    refetchInterval: 30_000,
  });
  if (!me) return null;

  const sections: { title: string; items: Item[] }[] = [
    { title: t("nav.operations"), items: [
      { to: "/alarms", icon: "bell", label: t("nav.alarms"), perm: "alarm.read", badge: counts.data?.open },
    ] },
    { title: t("nav.integrations"), items: [
      { to: "/connectors", icon: "plug", label: t("nav.connectors"), perm: "connector.read" },
    ] },
    { title: t("nav.platform"), items: [
      { to: "/platform/tenants", icon: "building", label: t("nav.tenants"), perm: "platform.manage" },
      { to: "/platform/admins", icon: "shield", label: t("nav.super_admins"), perm: "platform.manage" },
    ] },
    { title: t("nav.administration"), items: [
      { to: "/customers", icon: "building", label: t("nav.customers"), perm: "customer.read" },
      { to: "/users", icon: "users", label: t("nav.users"), perm: "user.read" },
      { to: "/settings", icon: "sliders", label: t("nav.settings"), perm: "settings.manage" },
    ] },
    { title: t("nav.governance"), items: [
      { to: "/audit", icon: "file", label: t("nav.audit"), perm: me.role === "super_admin" ? "platform.audit.read" : "audit.read" },
    ] },
  ];

  const changeLanguage = async (lang: string) => {
    setLanguage(lang);
    try {
      await api.patch("/api/v1/account", { language: lang });
      await refresh();
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <>
      <header className="topbar">
        <NavLink to="/" aria-label={t("nav.home")}><Wordmark /></NavLink>
        {me.tenant_name && <span className="tenant">{me.tenant_name}</span>}
        <div className="spacer">
          <div className="segmented" role="group" aria-label={t("account.language")}>
            {LANGUAGES.map((l) => (
              <button key={l} type="button" aria-pressed={i18n.language === l} onClick={() => void changeLanguage(l)}>
                {l.toUpperCase()}
              </button>
            ))}
          </div>
          <NavLink to="/account" className="btn ghost" style={{ height: 40, gap: 10 }}>
            <span style={{ textAlign: "left", lineHeight: 1.25 }}>
              <span style={{ display: "block", fontSize: 12, fontWeight: 600, color: "var(--text)" }}>{me.display_name}</span>
              <span style={{ display: "block", fontSize: 11 }} className="muted">{t(`roles.${me.role}`)}</span>
            </span>
          </NavLink>
          <button type="button" className="btn ghost" aria-label={t("nav.sign_out")} title={t("nav.sign_out")} onClick={() => void signOut()}>
            <Icon name="logout" />
          </button>
        </div>
      </header>
      <div className="body">
        <nav className="nav" aria-label={t("nav.main")}>
          {sections.map((sec) => {
            const items = sec.items.filter((i) => can(i.perm));
            if (!items.length) return null;
            return (
              <div key={sec.title}>
                <div className="sec">{sec.title}</div>
                {items.map((i) => (
                  <NavLink key={i.to} to={i.to} className={({ isActive }) => (isActive ? "active" : undefined)}>
                    <Icon name={i.icon} /> {i.label}
                    {!!i.badge && <span className="mono" style={{ marginLeft: "auto", fontSize: 11, padding: "1px 6px", borderRadius: 4, background: "var(--selected)", color: "var(--text)" }}>{i.badge}</span>}
                  </NavLink>
                ))}
              </div>
            );
          })}
          <div className="sec">{t("nav.personal")}</div>
          <NavLink to="/account" className={({ isActive }) => (isActive ? "active" : undefined)}>
            <Icon name="user" /> {t("nav.account")}
          </NavLink>
          <div className="version">Nexum v{__APP_VERSION__}</div>
        </nav>
        <main className="main">
          <ErrorBoundary key={pathname}>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>
    </>
  );
}

export function PageHead({ crumb, title, titleClass, children }: { crumb: React.ReactNode; title: string; titleClass?: string; children?: React.ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <div className="crumb">{crumb}</div>
        <h1 className={titleClass}>{title}</h1>
      </div>
      {children}
    </div>
  );
}
