import { LANGUAGES } from "../i18n";

/** Each language in its own name, whatever the interface language. */
const NAMES: Record<string, string> = { en: "English", it: "Italiano" };

/** The <option> list of every interface language, for a language <select>. */
export function LanguageOptions() {
  return (
    <>
      {LANGUAGES.map((l) => <option key={l} value={l} lang={l}>{NAMES[l] ?? l}</option>)}
    </>
  );
}
