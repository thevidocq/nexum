import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";

const NAMED = 10;

/** In a window that closes alarms or cases: which of their alarms no investigation has been about. The server says it, as
 *  for an approval; nothing for who does not work with the AI. */
export function NotAnalysed({ kind, ids }: { kind: "alarms" | "cases"; ids: string[] }) {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const { data } = useQuery({
    queryKey: ["not-analysed", kind, ...ids], enabled: can("ai.use") && ids.length > 0, gcTime: 0,
    queryFn: () => api.post<{ refs: string[] }>(`/api/v1/${kind}/not-analysed`, { [kind === "cases" ? "case_ids" : "alarm_ids"]: ids }),
  });
  const refs = data?.refs ?? [];
  if (!refs.length) return null;
  const more = refs.length - NAMED;
  return <p className="warn-text" role="status" style={{ margin: 0 }}>{more > 0
    ? t("cases.close_not_analysed_many", { total: refs.length, count: more, refs: refs.slice(0, NAMED).join(", ") })
    : t("cases.close_not_analysed", { count: refs.length, refs: new Intl.ListFormat(i18n.language, { type: "conjunction" }).format(refs) })}</p>;
}
