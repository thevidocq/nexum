import { useTranslation } from "react-i18next";

/** Values shown in words: the field's value is a key under this i18n section. */
const TRANSLATED: Record<string, string> = {
  state: "state", outcome: "outcome", from_state: "state", to_state: "state", proposed_outcome: "outcome",
  type: "journal.type", mode: "ai.mode_short",
};

/** Audit changes in words: "State: In progress → Waiting for organization", one per line. Field names are
 *  translated when known; identifiers (`…_id`) are left out, since the record already names the alarm and the author
 *  (the raw JSON is on the audit page). */
export function Changes({ changes }: { changes: Record<string, unknown> | null }) {
  const { t } = useTranslation();
  if (!changes) return null;
  const show = (key: string, v: unknown): string => {
    if (v === null || v === undefined || v === "") return "—";
    if (typeof v === "boolean") return v ? t("common.yes") : t("common.no");
    if (key === "value" && (v === 1 || v === -1)) return t(v === 1 ? "audit.value_up" : "audit.value_down");
    if (typeof v === "string" && TRANSLATED[key]) {
      const section = TRANSLATED[key];
      return t(section.endsWith(".type") || section.endsWith("_short") ? `${section}_${v}` : `${section}.${v}`, { defaultValue: v });
    }
    return typeof v === "object" ? JSON.stringify(v) : String(v);
  };
  const lines = Object.entries(changes).filter(([k]) => !k.endsWith("_id")).map(([k, v]) => {
    const label = t(`audit_fields.${k}`, { defaultValue: k });
    return Array.isArray(v) && v.length === 2 ? `${label}: ${show(k, v[0])} → ${show(k, v[1])}` : `${label}: ${show(k, v)}`;
  });
  return <>{lines.map((l) => <div key={l}>{l}</div>)}</>;
}
