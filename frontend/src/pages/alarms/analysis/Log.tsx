import { useTranslation } from "react-i18next";
import type { Investigation, InvestigationStep } from "../../../api/types";
import { formatDuration, formatNumber } from "../../../i18n";
import { result } from "../investigation/StepTable";
import { begunAt, clock, isOver, type Exchange, type Party } from "./trace";

/** The technical record: every exchange in a row, with its result, duration and tokens. */
export function Log({ run, exchanges, t: at, names, title, selected, onSelect }: {
  run: Investigation; exchanges: Exchange[]; t: number; names: Record<Party, string>; title: (e: Exchange) => string; selected?: number;
  onSelect: (id: number) => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="table-wrap analysis-log">
      <table className="tbl">
        <thead><tr><th>{t("analysis.col_time")}</th><th>{t("analysis.col_with")}</th><th>{t("analysis.col_what")}</th>
          <th>{t("analysis.col_result")}</th><th>{t("analysis.col_duration")}</th><th>{t("analysis.col_tokens")}</th></tr></thead>
        <tbody>
          {begunAt(exchanges, at).map((e) => {
            const over = isOver(e, at);
            return (
              <tr key={e.id} className={e.id === selected ? "selected" : undefined} onClick={() => onSelect(e.id)}>
                <td className="mono">{clock(e.from)}</td>
                <td>{names[e.party === "alarm" ? "model" : e.party]}</td>
                <td><button type="button" className="log-what" aria-pressed={e.id === selected}>{title(e)}</button></td>
                <td>{over ? <Outcome e={e} step={run.steps.find((s) => s.seq === e.seq)} /> : <span className="muted">{t("analysis.going_on")}</span>}</td>
                <td className="mono">{formatDuration(Math.round((over ? e.to! : at) - e.from))}</td>
                <td className="mono">{over && e.input_tokens + e.output_tokens > 0 ? `${formatNumber(e.input_tokens)} + ${formatNumber(e.output_tokens)}` : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** How an exchange ended, in a few words. */
export function Outcome({ e, step }: { e: Exchange; step?: InvestigationStep }) {
  const { t } = useTranslation();
  if (e.status === "failed" && e.error_code) return <span className="danger-text">{t(`errors.${e.error_code}`, {
    defaultValue: t(`investigation.reason_${e.error_code}`, { defaultValue: t("investigation.out_failed") }) })}</span>;
  if (step && step.kind !== "triage") return <>{result(step, t)}</>;
  return e.status === "failed" ? <span className="danger-text">{t("investigation.out_failed")}</span> : <>{t("analysis.done")}</>;
}
