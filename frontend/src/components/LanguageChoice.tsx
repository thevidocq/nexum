import { useTranslation } from "react-i18next";
import { LANGUAGES, setLanguage } from "../i18n";

const NAMES: Record<string, string> = { en: "English", it: "Italiano" };

/** Language of the pages before sign-in (sign-in, first access, password reset): remembered in the browser. */
export function LanguageChoice() {
  const { t, i18n } = useTranslation();
  return (
    <nav className="language-choice" aria-label={t("account.language")}>
      {LANGUAGES.map((l) => (
        <button key={l} type="button" lang={l} aria-current={i18n.language === l ? "true" : undefined} onClick={() => setLanguage(l)}>
          {NAMES[l] ?? l}
        </button>
      ))}
    </nav>
  );
}
