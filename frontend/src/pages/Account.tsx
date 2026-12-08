import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Language, SessionInfo } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ErrorAlert, useToast } from "../components/Feedback";
import { formatDateTime, setLanguage } from "../i18n";
import { PageHead } from "../layouts/Shell";
import { ThemePicker } from "../components/ThemePicker";
import { applyTheme, type Theme } from "../theme";
import { passwordProblems } from "./TokenPassword";
import { LanguageOptions } from "../components/LanguageOptions";

export function Account() {
  const { t, i18n } = useTranslation();
  const { me, refresh } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(me?.display_name ?? "");
  const [pw, setPw] = useState({ current: "", next: "", repeat: "" });
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api.get<SessionInfo[]>("/api/v1/account/sessions") });

  const saveProfile = useMutation({
    mutationFn: () => api.patch("/api/v1/account", { display_name: name }),
    onSuccess: async () => { await refresh(); toast.success(t("common.saved")); },
  });
  const saveLanguage = useMutation({
    mutationFn: (language: Language) => api.patch("/api/v1/account", { language }),
    onMutate: (language) => setLanguage(language), // the page switches at once; the server call follows
    onSuccess: () => refresh(),
    onError: (e) => { if (me?.language) setLanguage(me.language); toast.error(e); },
  });
  const saveTheme = useMutation({
    mutationFn: (theme: Theme) => api.patch("/api/v1/account", { theme }),
    onMutate: (theme) => applyTheme(theme), // the page switches at once; the server call follows
    onSuccess: () => refresh(),
    onError: (e) => { if (me) applyTheme(me.theme); toast.error(e); },
  });
  const changePw = useMutation({
    mutationFn: () => api.post("/api/v1/account/password", { current_password: pw.current, new_password: pw.next }),
    onSuccess: () => {
      setPw({ current: "", next: "", repeat: "" });
      void qc.invalidateQueries({ queryKey: ["sessions"] });
      toast.success(t("account.password_changed"));
    },
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api.del(`/api/v1/account/sessions/${id}`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["sessions"] }),
    onError: (e) => toast.error(e),
  });
  if (!me) return null;
  const problems = passwordProblems(pw.next);
  const pwInvalid = !pw.current || problems.length > 0 || pw.next !== pw.repeat;

  return (
    <>
      <PageHead crumb={t("nav.personal")} title={t("account.title")} />
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "flex-start" }}>
        <section className="panel" style={{ flex: "1 1 360px" }}>
          <div className="panel-head">{t("account.profile")}</div>
          <form className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}
            onSubmit={(e: FormEvent) => { e.preventDefault(); saveProfile.mutate(); }}>
            <ErrorAlert error={saveProfile.error} />
            <dl className="props">
              <dt>{t("users.email")}</dt><dd className="mono">{me.email}</dd>
              <dt>{t("users.role")}</dt><dd>{t(`roles.${me.role}`)}</dd>
              {me.tenant_name && <><dt>{t("account.tenant")}</dt><dd>{me.tenant_name}</dd></>}
              <dt>{t("users.mfa")}</dt><dd>{me.mfa_enabled ? <span className="tag">{t("users.mfa_on")}</span> : <span className="tag">{t("users.mfa_exempt")}</span>}</dd>
            </dl>
            <label className="field"><span>{t("users.name")}</span>
              <input className="input" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></label>
            <div><button className="btn primary" type="submit" disabled={saveProfile.isPending}>{t("common.save")}</button></div>
          </form>
        </section>
        <section className="panel" style={{ flex: "1 1 360px" }}>
          <div className="panel-head">{t("account.interface")}</div>
          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <label className="field" style={{ maxWidth: 280 }}><span>{t("account.language")}</span>
              <select className="input" value={i18n.language} onChange={(e) => saveLanguage.mutate(e.target.value as Language)}>
                <LanguageOptions />
              </select>
            </label>
            <span className="field"><span>{t("theme.label")}</span></span>
            <ThemePicker value={saveTheme.isPending && saveTheme.variables ? saveTheme.variables : me.theme}
              onChange={(th) => saveTheme.mutate(th)} />
            <span className="muted" style={{ fontSize: 12 }}>{t("theme.hint")}</span>
          </div>
        </section>
        <section className="panel" style={{ flex: "1 1 360px" }}>
          <div className="panel-head">{t("account.password")}</div>
          <form className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}
            onSubmit={(e: FormEvent) => { e.preventDefault(); if (!pwInvalid) changePw.mutate(); }}>
            <ErrorAlert error={changePw.error} />
            <label className="field"><span>{t("account.current_password")}</span>
              <input className="input" type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></label>
            <label className="field"><span>{t("password.new")}</span>
              <input className="input" type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} />
              {pw.next && problems.length > 0 && <span className="hint">{problems.map((p) => t(p)).join(" · ")}</span>}</label>
            <label className="field"><span>{t("password.repeat")}</span>
              <input className="input" type="password" autoComplete="new-password" value={pw.repeat} onChange={(e) => setPw({ ...pw, repeat: e.target.value })} /></label>
            <span className="hint muted">{t("account.password_hint")}</span>
            <div><button className="btn primary" type="submit" disabled={pwInvalid || changePw.isPending}>{t("account.change_password")}</button></div>
          </form>
        </section>
      </div>
      <section className="panel">
        <div className="panel-head">{t("account.sessions")}</div>
        <ErrorAlert error={sessions.error} />
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>{t("account.started")}</th><th>{t("account.last_seen")}</th><th>{t("account.expires")}</th><th>{t("audit.ip")}</th><th>{t("account.device")}</th><th /></tr></thead>
            <tbody>
              {sessions.data?.map((s) => (
                <tr key={s.id}>
                  <td className="mono muted">{formatDateTime(s.created_at)}</td>
                  <td className="mono muted">{formatDateTime(s.last_seen_at)}</td>
                  <td className="mono muted">{formatDateTime(s.expires_at)}</td>
                  <td className="mono muted">{s.ip ?? "—"}</td>
                  <td className="muted" title={s.user_agent ?? ""}>{browserName(s.user_agent, t("account.browser_on"))}</td>
                  <td className="actions">{s.current ? <span className="tag info">{t("account.this_session")}</span>
                    : <button className="btn small" type="button" onClick={() => revoke.mutate(s.id)}>{t("account.end_session")}</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

/** "Chrome on Windows" from a user agent; the full string stays as tooltip. */
function browserName(ua: string | null, on: string): string {
  if (!ua) return "—";
  const browser = /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Firefox\//.test(ua) ? "Firefox"
    : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : null;
  const os = /Windows/.test(ua) ? "Windows" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS X/.test(ua) ? "macOS"
    : /Android/.test(ua) ? "Android" : /Linux/.test(ua) ? "Linux" : null;
  if (!browser) return ua.slice(0, 40);
  return os ? on.replace("{{browser}}", browser).replace("{{os}}", os) : browser;
}
