import { useMutation } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { Language } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Feedback";
import { LanguageOptions } from "../../components/LanguageOptions";
import { ThemePicker } from "../../components/ThemePicker";
import { formatDateTime, type HourFormat, setLanguage } from "../../i18n";
import { applyTheme, type Theme } from "../../theme";
import { SetRow } from "./SetRow";

/** The time zones to choose from: those the browser knows, and the one chosen on another. */
const zones = (chosen: string) => {
  const known = ["UTC", ...Intl.supportedValuesOf("timeZone").filter((z) => z !== "UTC")];
  return chosen === "auto" || known.includes(chosen) ? known : [chosen, ...known];
};

/** Language, dates and times, theme: applied at once, saved for the user on every browser. */
export function InterfacePanel() {
  const { t, i18n } = useTranslation();
  const { me, refresh } = useAuth();
  const toast = useToast();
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
  const saveTime = useMutation({
    mutationFn: (time: { time_zone?: string; hour_format?: HourFormat }) => api.patch("/api/v1/account", time),
    onSuccess: () => refresh(),
    onError: (e) => toast.error(e),
  });
  if (!me) return null;
  return (
    <section className="panel">
      <div className="panel-head">{t("account.interface")}</div>
      <div className="set-rows">
        <SetRow label={t("account.language")} desc={t("account.language_desc")}>
          <select className="input" value={i18n.language} aria-label={t("account.language")}
            onChange={(e) => saveLanguage.mutate(e.target.value as Language)}>
            <LanguageOptions />
          </select>
        </SetRow>
        <SetRow label={t("account.time_zone")} desc={t("account.time_zone_desc")}>
          <select className="input" value={saveTime.isPending && saveTime.variables.time_zone ? saveTime.variables.time_zone : me.time_zone} aria-label={t("account.time_zone")}
            onChange={(e) => saveTime.mutate({ time_zone: e.target.value })}>
            <option value="auto">{t("account.time_zone_auto", { zone: Intl.DateTimeFormat().resolvedOptions().timeZone })}</option>
            {zones(me.time_zone).map((z) => <option key={z} value={z}>{z}</option>)}
          </select>
        </SetRow>
        <SetRow label={t("account.hour_format")} desc={t("account.hour_format_desc", { example: formatDateTime(new Date()) })}>
          <select className="input" value={saveTime.isPending && saveTime.variables.hour_format ? saveTime.variables.hour_format : me.hour_format} aria-label={t("account.hour_format")}
            onChange={(e) => saveTime.mutate({ hour_format: e.target.value as HourFormat })}>
            <option value="24h">{t("account.hours_24")}</option><option value="12h">{t("account.hours_12")}</option>
          </select>
        </SetRow>
        <SetRow label={t("theme.label")} desc={t("theme.hint")}>
          <ThemePicker value={saveTheme.isPending && saveTheme.variables ? saveTheme.variables : me.theme}
            onChange={(th) => saveTheme.mutate(th)} />
        </SetRow>
      </div>
    </section>
  );
}
