import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { organizationQuery } from "../../components/pools";

interface Trend {
  received_by_hour: number[];
  received_24h: number;
  closed_24h: number;
  open_by_severity: Record<"critical" | "high" | "medium" | "low", number>;
}
const SEVS = ["critical", "high", "medium", "low"] as const;

/** A compact band above the queue: open alarms by severity, unassigned, received and closed in 24 hours; of the filtered
 *  organizations only. */
export function QueueTrend({ unassigned, organizationIds, ready, refreshMs }: {
  unassigned?: number; organizationIds: string[]; ready: boolean; refreshMs: number;
}) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["alarm-trend", organizationIds], queryFn: () => api.get<Trend>(`/api/v1/alarms/trend${organizationQuery(organizationIds)}`), enabled: ready, refetchInterval: refreshMs });
  const d = q.data;
  if (!d) return null;
  const open = SEVS.reduce((n, s) => n + d.open_by_severity[s], 0);
  return (
    <section className="trend" aria-label={t("trend.title")}>
      <div className="trend-cell">
        <div className="trend-label">{t("trend.open")}</div>
        <div className="trend-value">{open}</div>
        <div className="sev-bar" aria-hidden="true">
          {SEVS.map((s) => d.open_by_severity[s] > 0 && <span key={s} className={s} style={{ flexGrow: d.open_by_severity[s] }} />)}
        </div>
        <div className="trend-sub">{SEVS.map((s) => `${t(`severity.${s}`)} ${d.open_by_severity[s]}`).join(" · ")}</div>
      </div>
      <div className="trend-cell">
        <div className="trend-label">{t("trend.unassigned")}</div>
        <div className="trend-value">{unassigned ?? "—"}</div>
      </div>
      <div className="trend-cell wide">
        <div className="trend-label">{t("trend.received_24h")}</div>
        <div className="trend-row">
          <div className="trend-value">{d.received_24h}</div>
          <Spark values={d.received_by_hour} />
        </div>
      </div>
      <div className="trend-cell">
        <div className="trend-label">{t("trend.closed_24h")}</div>
        <div className="trend-value">{d.closed_24h}</div>
      </div>
    </section>
  );
}

/** Hourly bars of the last 24 hours, oldest on the left. */
function Spark({ values }: { values: number[] }) {
  const max = Math.max(1, ...values);
  return (
    <svg className="spark" viewBox={`0 0 ${values.length * 6} 28`} preserveAspectRatio="none" aria-hidden="true">
      {values.map((v, i) => {
        const h = v ? Math.max(2, (v / max) * 28) : 1;
        return <rect key={i} x={i * 6} y={28 - h} width={4} height={h} rx={1} className={v ? "on" : "off"} />;
      })}
    </svg>
  );
}
