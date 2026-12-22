import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { organizationQuery } from "../../components/pools";

interface CaseTrend {
  open_by_severity: Record<"critical" | "high" | "medium" | "low", number>;
  to_verify: number;
  opened_24h: number;
  confirmed_24h: number;
}
const SEVS = ["critical", "high", "medium", "low"] as const;

/** A compact band above the cases table: open cases by severity, how many are to verify, opened and confirmed in
 *  24 hours, of the filtered organizations only. The to-verify count is the operational pressure — cases still waiting for a decision. */
export function CasesTrend({ organizationIds, ready, refreshMs }: { organizationIds: string[]; ready: boolean; refreshMs: number }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["case-trend", organizationIds], queryFn: () => api.get<CaseTrend>(`/api/v1/cases/trend${organizationQuery(organizationIds)}`), enabled: ready, refetchInterval: refreshMs });
  const d = q.data;
  if (!d) return null;
  const open = SEVS.reduce((n, s) => n + d.open_by_severity[s], 0);
  return (
    <section className="trend" aria-label={t("cases.trend_title")}>
      <div className="trend-cell">
        <div className="trend-label">{t("cases.trend_open")}</div>
        <div className="trend-value">{open}</div>
        <div className="sev-bar" aria-hidden="true">
          {SEVS.map((s) => d.open_by_severity[s] > 0 && <span key={s} className={s} style={{ flexGrow: d.open_by_severity[s] }} />)}
        </div>
        <div className="trend-sub">{SEVS.map((s) => `${t(`severity.${s}`)} ${d.open_by_severity[s]}`).join(" · ")}</div>
      </div>
      <div className="trend-cell">
        <div className="trend-label">{t("cases.trend_to_verify")}</div>
        <div className="trend-value">{d.to_verify}</div>
      </div>
      <div className="trend-cell">
        <div className="trend-label">{t("cases.trend_opened_24h")}</div>
        <div className="trend-value">{d.opened_24h}</div>
      </div>
      <div className="trend-cell">
        <div className="trend-label">{t("cases.trend_confirmed_24h")}</div>
        <div className="trend-value">{d.confirmed_24h}</div>
      </div>
    </section>
  );
}
