import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { ListTrend } from "../../components/ListTrend";
import { organizationQuery } from "../../components/pools";

interface CaseTrend {
  open_by_severity: Record<"critical" | "high" | "medium" | "low", number>;
  to_verify: number;
  opened_24h: number;
  opened_by_hour: number[];
  confirmed_24h: number;
}

/** A compact band above the cases table: open cases by severity, how many are to verify, opened and confirmed in
 *  24 hours, of the filtered organizations only. The to-verify count is the operational pressure — cases still waiting for a decision. */
export function CasesTrend({ organizationIds, ready, refreshMs }: { organizationIds: string[]; ready: boolean; refreshMs: number }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["case-trend", organizationIds], queryFn: () => api.get<CaseTrend>(`/api/v1/cases/trend${organizationQuery(organizationIds)}`), enabled: ready, refetchInterval: refreshMs });
  const d = q.data;
  if (!d) return null;
  return <ListTrend title={t("cases.trend_title")} open={{ label: t("trend.open"), bySeverity: d.open_by_severity }}
    waiting={{ label: t("cases.trend_to_verify"), value: d.to_verify }}
    arrived={{ label: t("cases.trend_opened_24h"), value: d.opened_24h, byHour: d.opened_by_hour }}
    settled={{ label: t("cases.trend_confirmed_24h"), value: d.confirmed_24h }} />;
}
