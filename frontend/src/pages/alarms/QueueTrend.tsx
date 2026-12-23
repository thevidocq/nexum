import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { ListTrend } from "../../components/ListTrend";
import { organizationQuery } from "../../components/pools";

interface Trend {
  received_by_hour: number[];
  received_24h: number;
  closed_24h: number;
  open_by_severity: Record<"critical" | "high" | "medium" | "low", number>;
}

/** A compact band above the queue: open alarms by severity, unassigned, received and closed in 24 hours; of the filtered
 *  organizations only. */
export function QueueTrend({ unassigned, organizationIds, ready, refreshMs }: {
  unassigned?: number; organizationIds: string[]; ready: boolean; refreshMs: number;
}) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["alarm-trend", organizationIds], queryFn: () => api.get<Trend>(`/api/v1/alarms/trend${organizationQuery(organizationIds)}`), enabled: ready, refetchInterval: refreshMs });
  const d = q.data;
  if (!d) return null;
  return <ListTrend title={t("trend.title")} open={{ label: t("trend.open"), bySeverity: d.open_by_severity }}
    waiting={{ label: t("trend.unassigned"), value: unassigned ?? "—" }}
    arrived={{ label: t("trend.received_24h"), value: d.received_24h, byHour: d.received_by_hour }}
    settled={{ label: t("trend.closed_24h"), value: d.closed_24h }} />;
}
