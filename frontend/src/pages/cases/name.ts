import { useTranslation } from "react-i18next";
import i18n, { formatDateTime } from "../../i18n";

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

/** The name in a title or a row: the one given, else the subjects alone, else the full one (a case of no account nor host). */
export function useShortCaseName(): (of: { name: string | null; subjects: string[] }) => string {
  const full = useCaseName();
  return (of) => of.name ?? (shortName(of.subjects) || full(of));
}

/** The subjects alone, for a title or a row: "p.bianchi, e.russo, OSL-PACS01 +3" (an account without its domain). */
function shortName(subjects: string[]): string {
  const shown = subjects.slice(0, 3).map((x) => x.split("@")[0]).join(", ");
  return subjects.length > 3 ? `${shown} +${subjects.length - 3}` : shown;
}

/** From the first to the last event, both in full. */
export function formatWindow(from: string | null, to: string | null): string {
  return from ? `${formatDateTime(from)} → ${formatDateTime(to ?? from)}` : "—";
}

/** "16 h 47 min" between two times. */
export function formatSpan(from: string | null, to: string | null): string {
  if (!from || !to) return "";
  const m = Math.max(0, Math.round((new Date(to).getTime() - new Date(from).getTime()) / 60000));
  return m < 60 ? i18n.t("cases.span_minutes", { m })
    : i18n.t("cases.span_hours", { h: Math.floor(m / 60), m: String(m % 60).padStart(2, "0") });
}
