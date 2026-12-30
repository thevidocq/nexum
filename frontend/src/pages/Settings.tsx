import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Language, TenantSettings } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { readAgainOnConflict } from "../components/conflict";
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

interface Form { lang: Language; theme: Theme; warn: number; release: number }

/** Defaults for users who have not chosen their own. */
function GeneralSettings() {
  const { t } = useTranslation();
  const { refresh } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["tenant-settings"], queryFn: () => api.get<TenantSettings>("/api/v1/settings") });
  // What is being changed stays when the settings are read again (another tab, someone else's save).
  const [draft, setDraft] = useState<Partial<Form>>({});
  const f: Form = { lang: q.data?.default_language ?? "en", theme: q.data?.default_theme ?? "dark",
    warn: q.data?.stalled_warn_hours ?? 4, release: q.data?.stalled_release_hours ?? 0, ...draft };
  const set = (p: Partial<Form>) => setDraft((d) => ({ ...d, ...p }));

  const save = useMutation({
    mutationFn: () => api.patch<TenantSettings>("/api/v1/settings", { version: q.data?.version, default_language: f.lang,
      default_theme: f.theme, stalled_warn_hours: f.warn, stalled_release_hours: f.warn ? f.release : 0 }),
    onSuccess: async (data) => {
      qc.setQueryData(["tenant-settings"], data);
      setDraft({});
      await refresh();
      toast.success(t("common.saved"));
    },
    onError: readAgainOnConflict(qc, ["tenant-settings"]), // the next save is on the new version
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
            <select className="input" value={f.lang} onChange={(e) => set({ lang: e.target.value as Language })}>
              <LanguageOptions />
            </select>
          </label>
          <div className="field"><span>{t("settings.default_theme")}</span>
            <ThemePicker value={f.theme} onChange={(theme) => set({ theme })} disabled={!q.data} />
          </div>
          <div className="setting-group">
            <div className="setting-group-head">{t("settings.stalled")}</div>
            <p className="muted" style={{ margin: "0 0 12px" }}>{t("settings.stalled_hint")}</p>
            <label className="field" style={{ maxWidth: 360 }}><span>{t("settings.stalled_warn")}</span>
              <IntInput className="input" min={0} max={720} value={f.warn} onChange={(warn) => set({ warn })} />
              <span className="hint">{t("settings.stalled_warn_hint")}</span></label>
            <label className="field" style={{ maxWidth: 360 }}><span>{t("settings.stalled_release")}</span>
              <IntInput className="input" min={0} max={720} value={f.warn ? f.release : 0} disabled={f.warn === 0} onChange={(release) => set({ release })} />
              <span className="hint">{t("settings.stalled_release_hint")}</span></label>
          </div>
          <div><button className="btn primary" type="submit" disabled={!q.data || save.isPending}>{t("common.save")}</button></div>
        </form>
      </section>
    </>
  );
}
