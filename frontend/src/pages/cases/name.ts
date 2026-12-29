import { useTranslation } from "react-i18next";
import i18n from "../../i18n";

/** The name an analyst gave the case, or else one from its subjects (accounts first, then hosts): "Alarms correlated on a and b" (and N more). */
export function useCaseName(): (of: { name: string | null; subjects: string[] }) => string {
  const { t } = useTranslation();
  return ({ name, subjects }) => {
    if (name) return name;
    if (!subjects.length) return t("cases.name_none");
    if (subjects.length === 1) return t("cases.name_one", { a: subjects[0] });
    if (subjects.length === 2) return t("cases.name_two", { a: subjects[0], b: subjects[1] });
    return t("cases.name_more", { a: subjects[0], b: subjects[1], count: subjects.length - 2 });
  };
}

/** The subjects alone, for a title or a row: "p.bianchi, e.russo, OSL-PACS01 +3" (an account without its domain). */
export function shortName(subjects: string[]): string {
  const shown = subjects.slice(0, 3).map((x) => x.split("@")[0]).join(", ");
  return subjects.length > 3 ? `${shown} +${subjects.length - 3}` : shown;
}

/** "10/12 03:39 → 20:26" (the day once when it does not change). */
export function formatWindow(from: string | null, to: string | null): string {
  if (!from) return "—";
  const day = new Intl.DateTimeFormat(i18n.language, { day: "2-digit", month: "2-digit" });
  const time = new Intl.DateTimeFormat(i18n.language, { hour: "2-digit", minute: "2-digit" });
  const a = new Date(from);
  const b = new Date(to ?? from);
  const start = `${day.format(a)} ${time.format(a)}`;
  return day.format(a) === day.format(b) ? `${start} → ${time.format(b)}` : `${start} → ${day.format(b)} ${time.format(b)}`;
}

/** "10/12" */
export function formatDay(iso: string): string {
  return new Intl.DateTimeFormat(i18n.language, { day: "2-digit", month: "2-digit" }).format(new Date(iso));
}

/** "03:39" */
export function formatTime(iso: string): string {
  return new Intl.DateTimeFormat(i18n.language, { hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

/** "10/12 03:39": day and time, for rows. */
export function formatShort(iso: string | null): string {
  return iso ? `${formatDay(iso)} ${formatTime(iso)}` : "—";
}

/** "16 h 47 min" between two times. */
export function formatSpan(from: string | null, to: string | null): string {
  if (!from || !to) return "";
  const m = Math.max(0, Math.round((new Date(to).getTime() - new Date(from).getTime()) / 60000));
  return m < 60 ? i18n.t("cases.span_minutes", { m })
    : i18n.t("cases.span_hours", { h: Math.floor(m / 60), m: String(m % 60).padStart(2, "0") });
}
