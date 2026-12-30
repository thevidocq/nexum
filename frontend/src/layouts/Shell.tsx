import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { Icon, Wordmark } from "../components/Icon";
import { useEscape } from "../components/useEscape";
import { useListAddress } from "../components/listAddress";
import { rememberHelpReturn } from "./helpReturn";

interface Item {
  to: string;
  icon: string;
  label: string;
  perm: string;
  badge?: number;
}

export function Shell() {
  const { t } = useTranslation();
  const { me, can, signOut } = useAuth();
  // The router's location (not window.location): Shell re-renders on navigation, so the error
  // boundary resets when the page changes and only then.
  const { pathname } = useLocation();
  // Narrow screens: the sidebar is a drawer, closed again on every navigation.
  const [menuOpen, setMenuOpen] = useState(false);
  useEscape(menuOpen, () => setMenuOpen(false));
  useEffect(() => setMenuOpen(false), [pathname]);
  // Desktop: the sidebar folds into a rail of icons; the choice is kept in this browser.
  const [rail, setRail] = useState(() => readRail());
  // The analysis of an investigation needs the width: the sidebar folds while it is open, then goes back to the choice.
  const analysis = /^\/alarms\/[^/]+\/analysis$/.test(pathname);
  useEffect(() => {
    if (!analysis) return;
    setRail(true);
    return () => setRail(readRail());
  }, [analysis]);
  const toggleRail = () => setRail((r) => { writeRail(!r); return !r; });
  const cases = useQuery({
    queryKey: ["case-counts"],
    queryFn: () => api.get<Record<string, number>>("/api/v1/cases/counts"),
    enabled: can("alarm.read"),
    refetchInterval: 30_000,
  });
  const listAddress = useListAddress();
  const counts = useQuery({
    queryKey: ["alarm-counts"],
    queryFn: () => api.get<Record<string, number>>("/api/v1/alarms/counts"),
    enabled: can("alarm.read"),
    refetchInterval: 30_000,
  });
  // What waits for a decision: a verdict to approve, or one with something left for the analyst.
  const toDecide = (c?: Record<string, number>) => c && (c.awaiting ?? 0) + (c.needs_analyst ?? 0);
  if (!me) return null;

  // The two lists open as the user left them, filters included.
  const sections: { title: string; items: Item[] }[] = [
    { title: t("nav.operations"), items: [
      // Two zones: the badges count what waits for a decision (verdicts of the AI), else the open alarms.
      { to: listAddress("/alarms"), icon: "bell", label: t("nav.alarms"), perm: "alarm.read",
        badge: can("ai.use") ? toDecide(counts.data) : counts.data?.open },
      { to: listAddress("/cases"), icon: "layers", label: t("nav.cases"), perm: "alarm.read",
        badge: can("ai.use") ? toDecide(cases.data) : cases.data?.open },
    ] },
    { title: t("nav.platform"), items: [
      { to: "/platform/tenants", icon: "building", label: t("nav.tenants"), perm: "platform.manage" },
      { to: "/platform/admins", icon: "shield", label: t("nav.super_admins"), perm: "platform.manage" },
      { to: "/platform/ai", icon: "spark", label: t("nav.ai"), perm: "platform.manage" },
      { to: "/platform/integrations", icon: "plug", label: t("nav.integrations"), perm: "platform.manage" },
      { to: "/platform/status", icon: "activity", label: t("nav.status"), perm: "platform.manage" },
    ] },
    { title: t("nav.administration"), items: [
      { to: "/organizations", icon: "building", label: t("nav.organizations"), perm: "organization.read" },
      { to: "/users", icon: "users", label: t("nav.users"), perm: "user.read" },
      { to: "/settings", icon: "sliders", label: t("nav.settings"), perm: "settings.manage" },
    ] },
    { title: t("nav.governance"), items: [
      { to: "/status", icon: "activity", label: t("nav.status"), perm: "connector.read" },
      { to: "/audit", icon: "file", label: t("nav.audit"), perm: me.role === "super_admin" ? "platform.audit.read" : "audit.read" },
    ] },
  ];

  const context = me.tenant_name ?? t("nav.platform");
  return (
    <div className={`app${rail ? " rail" : ""}`}>
      <header className="topbar">
        <button type="button" className="icon-btn menu-toggle" aria-label={t("nav.menu")} aria-expanded={menuOpen}
          onClick={() => setMenuOpen((o) => !o)}>
          <Icon name={menuOpen ? "x" : "menu"} size={20} />
        </button>
        <NavLink to="/" aria-label={t("nav.home")}><Wordmark /></NavLink>
        <span className="tenant">{context}</span>
      </header>
      {menuOpen && <div className="nav-backdrop" onClick={() => setMenuOpen(false)} />}
      <aside className={`sidebar${menuOpen ? " open" : ""}`}>
        <div className="brand">
          <NavLink to="/" aria-label={t("nav.home")}><Wordmark /></NavLink>
          <button type="button" className="icon-btn rail-toggle" onClick={toggleRail} aria-expanded={!rail}
            aria-label={rail ? t("nav.expand") : t("nav.collapse")} title={rail ? t("nav.expand") : t("nav.collapse")}>
            <Icon name="sidebar" size={18} />
          </button>
          <span className="brand-version">v{__APP_VERSION__}</span>
        </div>
        <div className="sidebar-context">
          <div className="eyebrow">{me.tenant_name ? t("nav.tenant") : t("nav.console")}</div>
          <strong className="context-name" title={context}>{context}</strong>
        </div>
        <nav className="nav" aria-label={t("nav.main")}>
          {sections.map((sec) => {
            const items = sec.items.filter((i) => can(i.perm));
            if (!items.length) return null;
            return (
              <div key={sec.title} className="nav-group">
                <div className="sec">{sec.title}</div>
                {items.map((i) => (
                  <NavLink key={i.icon + i.label} to={i.to} title={rail ? i.label : undefined}
                    className={({ isActive }) => (isActive ? "active" : undefined)}>
                    <Icon name={i.icon} /> <span className="nav-label">{i.label}</span>
                    {!!i.badge && <span className="nav-count mono">{i.badge}</span>}
                  </NavLink>
                ))}
              </div>
            );
          })}
        </nav>
        <AccountCard name={me.display_name} role={t(`roles.${me.role}`)} onSignOut={() => void signOut()} />
      </aside>
      <main className="main">
        <ErrorBoundary key={pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}

const RAIL_KEY = "nexum.sidebar.rail";
function readRail(): boolean {
  try { return localStorage.getItem(RAIL_KEY) === "1"; } catch { return false; }
}
function writeRail(on: boolean) {
  try { if (on) localStorage.setItem(RAIL_KEY, "1"); else localStorage.removeItem(RAIL_KEY); } catch { /* storage unavailable */ }
}

export function initials(name: string): string {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("") || "?";
}

/** Who is signed in, at the bottom of the sidebar (as in Mentis): opens the account page; the guide and sign out
 *  at hand. */
function AccountCard({ name, role, onSignOut }: { name: string; role: string; onSignOut: () => void }) {
  const { t } = useTranslation();
  const { pathname, search } = useLocation();
  return (
    <div className="sidebar-footer"><div className="account-card">
      <NavLink to="/account" className="account-who" title={name}>
        <span className="avatar" aria-hidden="true">{initials(name)}</span>
        <span className="account-names">
          <span className="account-name">{name}</span>
          <span className="account-role">{role}</span>
        </span>
      </NavLink>
      <NavLink to="/help" className="icon-btn" aria-label={t("help.title")} title={t("help.title")}
        onClick={() => rememberHelpReturn(pathname + search)}>
        <Icon name="help" />
      </NavLink>
      <button type="button" className="icon-btn danger" aria-label={t("nav.sign_out")} title={t("nav.sign_out")} onClick={onSignOut}>
        <Icon name="logout" />
      </button>
    </div></div>
  );
}

export function PageHead({ crumb, title, titleClass, sub, children }: { crumb: React.ReactNode; title: string; titleClass?: string; sub?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <div className="crumb">{crumb}</div>
        <h1 className={titleClass}>{title}</h1>
        {sub && <div className="page-sub">{sub}</div>}
      </div>
      {children}
    </div>
  );
}
