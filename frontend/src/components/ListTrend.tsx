import { useTranslation } from "react-i18next";

const SEVS = ["critical", "high", "medium", "low"] as const;
interface Figure { label: string; value: number | string }

/** The compact band above a list (alarms, cases): what is open by severity, what waits, what arrived in 24 hours with
 *  its hourly bars, what was settled in 24 hours. One component, so the two pages stay alike. */
export function ListTrend({ title, open, waiting, arrived, settled }: {
  title: string; open: { label: string; bySeverity: Record<(typeof SEVS)[number], number> };
  waiting: Figure; arrived: Figure & { byHour: number[] }; settled: Figure;
}) {
  const { t } = useTranslation();
  const n = open.bySeverity;
  return (
    <section className="trend" aria-label={title}>
      <div className="trend-cell">
        <div className="trend-label">{open.label}</div>
        <div className="trend-value">{SEVS.reduce((sum, s) => sum + n[s], 0)}</div>
        <div className="sev-bar" aria-hidden="true">
          {SEVS.map((s) => n[s] > 0 && <span key={s} className={s} style={{ flexGrow: n[s] }} />)}
        </div>
        <div className="trend-sub">{SEVS.map((s) => `${t(`severity.${s}`)} ${n[s]}`).join(" · ")}</div>
      </div>
      <div className="trend-cell">
        <div className="trend-label">{waiting.label}</div>
        <div className="trend-value">{waiting.value}</div>
      </div>
      <div className="trend-cell wide">
        <div className="trend-label">{arrived.label}</div>
        <div className="trend-row">
          <div className="trend-value">{arrived.value}</div>
          <Spark values={arrived.byHour} />
        </div>
      </div>
      <div className="trend-cell">
        <div className="trend-label">{settled.label}</div>
        <div className="trend-value">{settled.value}</div>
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
