import { useMutation } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { Language } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Feedback";
import { LanguageOptions } from "../../components/LanguageOptions";
import { ThemePicker } from "../../components/ThemePicker";
import { setLanguage } from "../../i18n";
import { applyTheme, type Theme } from "../../theme";
import { SetRow } from "./SetRow";

/** Language and theme: applied at once, saved for the user on every browser. */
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
        <SetRow label={t("theme.label")} desc={t("theme.hint")}>
          <ThemePicker value={saveTheme.isPending && saveTheme.variables ? saveTheme.variables : me.theme}
            onChange={(th) => saveTheme.mutate(th)} />
        </SetRow>
      </div>
    </section>
  );
}
