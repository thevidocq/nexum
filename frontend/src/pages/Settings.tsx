import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Language, TenantSettings } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ErrorAlert, useToast } from "../components/Feedback";
import { ThemePicker } from "../components/ThemePicker";
import { PageHead } from "../layouts/Shell";
import type { Theme } from "../theme";
import { LanguageOptions } from "../components/LanguageOptions";
import { useSearchParams } from "react-router-dom";
import { IntInput } from "./ai/IntInput";
import { TenantAi } from "./ai/TenantAi";
import { DataSettings } from "./DataSettings";
import { Guardrails } from "./guardrails/Guardrails";

const TABS = ["general", "ai", "guardrails", "data"] as const;

/** Settings of the Tenant Admin's own tenant: defaults for users who have not chosen their own. */
export function TenantSettingsPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((x) => x === params.get("tab")) ?? "general";
  return (
    <>
      <PageHead crumb={t("nav.administration")} title={t("settings.title")} />
      <div className="tabs" role="tablist">
        {TABS.map((x) => (
          <button key={x} role="tab" type="button" aria-selected={tab === x}
            onClick={() => setParams(x === "general" ? {} : { tab: x }, { replace: true })}>{t(`settings.tab_${x}`)}</button>
        ))}
      </div>
      {tab === "general" && <GeneralSettings />}
      {tab === "ai" && <TenantAi />}
      {tab === "guardrails" && <Guardrails level="tenant" endpoint="/api/v1/guardrails" />}
      {tab === "data" && <DataSettings />}
    </>
  );
}

/** Defaults for users who have not chosen their own. */
function GeneralSettings() {
  const { t } = useTranslation();
  const { refresh } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["tenant-settings"], queryFn: () => api.get<TenantSettings>("/api/v1/settings") });
  const [lang, setLang] = useState<Language>("en");
  const [theme, setTheme] = useState<Theme>("dark");
  const [warn, setWarn] = useState(4);
  const [release, setRelease] = useState(0);
  useEffect(() => {
    if (q.data) { setLang(q.data.default_language); setTheme(q.data.default_theme);
      setWarn(q.data.stalled_warn_hours); setRelease(q.data.stalled_release_hours); }
  }, [q.data]);

  const save = useMutation({
    mutationFn: () => api.patch<TenantSettings>("/api/v1/settings", { version: q.data?.version, default_language: lang, default_theme: theme, stalled_warn_hours: warn, stalled_release_hours: warn ? release : 0 }),
    onSuccess: async (data) => {
      qc.setQueryData(["tenant-settings"], data);
      await refresh();
      toast.success(t("common.saved"));
    },
  });

  return (
    <>
      <section className="panel" style={{ maxWidth: 720 }}>
        <div className="panel-head">{t("settings.defaults")}</div>
        <form className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 16 }}
          onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }}>
          <p className="muted" style={{ margin: 0 }}>{t("settings.defaults_hint")}</p>
          <ErrorAlert error={q.error ?? save.error} />
          <label className="field" style={{ maxWidth: 280 }}><span>{t("settings.default_language")}</span>
            <select className="input" value={lang} onChange={(e) => setLang(e.target.value as Language)}>
              <LanguageOptions />
            </select>
          </label>
          <div className="field"><span>{t("settings.default_theme")}</span>
            <ThemePicker value={theme} onChange={setTheme} disabled={!q.data} />
          </div>
          <div className="setting-group">
            <div className="setting-group-head">{t("settings.stalled")}</div>
            <p className="muted" style={{ margin: "0 0 12px" }}>{t("settings.stalled_hint")}</p>
            <label className="field" style={{ maxWidth: 360 }}><span>{t("settings.stalled_warn")}</span>
              <IntInput className="input" min={0} max={720} value={warn} onChange={setWarn} />
              <span className="hint">{t("settings.stalled_warn_hint")}</span></label>
            <label className="field" style={{ maxWidth: 360 }}><span>{t("settings.stalled_release")}</span>
              <IntInput className="input" min={0} max={720} value={warn ? release : 0} disabled={warn === 0} onChange={setRelease} />
              <span className="hint">{t("settings.stalled_release_hint")}</span></label>
          </div>
          <div><button className="btn primary" type="submit" disabled={!q.data || save.isPending}>{t("common.save")}</button></div>
        </form>
      </section>
    </>
  );
}
