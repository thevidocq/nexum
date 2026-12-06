import { useTranslation } from "react-i18next";

const HIDDEN = new Set(["entry_id"]);
const TRANSLATED: Record<string, string> = { state: "state", outcome: "outcome", from_state: "state", to_state: "state" };

/** Audit changes in words: "state: In progress → Waiting for organization", one per line (the raw JSON is on the audit page). */
export function Changes({ changes }: { changes: Record<string, unknown> | null }) {
  const { t } = useTranslation();
  if (!changes) return null;
  const show = (key: string, v: unknown): string => {
    if (v === null || v === undefined || v === "") return "—";
    if (typeof v === "boolean") return v ? t("common.yes") : t("common.no");
    if (typeof v === "string" && TRANSLATED[key]) return t(`${TRANSLATED[key]}.${v}`, { defaultValue: v });
    return typeof v === "object" ? JSON.stringify(v) : String(v);
  };
  const lines = Object.entries(changes).filter(([k]) => !HIDDEN.has(k)).map(([k, v]) =>
    Array.isArray(v) && v.length === 2 ? `${k}: ${show(k, v[0])} → ${show(k, v[1])}` : `${k}: ${show(k, v)}`);
  return <>{lines.map((l) => <div key={l}>{l}</div>)}</>;
}
