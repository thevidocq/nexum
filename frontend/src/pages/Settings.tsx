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
import { TenantAi } from "./ai/TenantAi";

/** Settings of the Tenant Admin's own tenant: defaults for users who have not chosen their own. */
export function TenantSettingsPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "ai" ? "ai" : "general";
  return (
    <>
      <PageHead crumb={t("nav.administration")} title={t("settings.title")} />
      <div className="tabs" role="tablist">
        {(["general", "ai"] as const).map((x) => (
          <button key={x} role="tab" type="button" aria-selected={tab === x}
            onClick={() => setParams(x === "general" ? {} : { tab: x }, { replace: true })}>{t(`settings.tab_${x}`)}</button>
        ))}
      </div>
      {tab === "general" ? <GeneralSettings /> : <TenantAi />}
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
  useEffect(() => {
    if (q.data) { setLang(q.data.default_language); setTheme(q.data.default_theme); }
  }, [q.data]);

  const save = useMutation({
    mutationFn: () => api.patch<TenantSettings>("/api/v1/settings", { version: q.data?.version, default_language: lang, default_theme: theme }),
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
          <div><button className="btn primary" type="submit" disabled={!q.data || save.isPending}>{t("common.save")}</button></div>
        </form>
      </section>
    </>
  );
}
