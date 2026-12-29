import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { CaseAnalysis, Severity } from "../../../api/types";
import type { CaseDetail } from "../../cases/api";
import { formatDay, formatTime, shortName, useCaseName } from "../../cases/name";
import { AnalysisState, investigated } from "../investigation/CaseAnalyses";
import { inTimeOrder } from "./order";

/** The analyses of a case on the analysis page, as the timeline of its overview: its alarms in time order, then the case,
 *  each with where its analysis is. The one chosen is shown under it. */
export function CaseAnalysisPicker({ kase, analyses, own, chosen, onChoose }: {
  kase: CaseDetail; analyses: CaseAnalysis[];
  /** The case's own investigation. */
  own: CaseAnalysis & { run_id: string }; chosen: string; onChoose: (runId: string) => void;
}) {
  const { t } = useTranslation();
  const caseName = useCaseName();
  const row = (a: CaseAnalysis & { run_id: string }, severity: Severity | undefined, at: string | undefined, number: string | null, title: string, when: ReactNode) => (
    <li key={a.run_id}>
      <button type="button" className="tline-row" aria-pressed={a.run_id === chosen} onClick={() => onChoose(a.run_id)}>
        <span className="tline-at">{at && <><span className="tline-day">{formatDay(at)} </span>{formatTime(at)}</>}</span>
        <span className={`sq ${severity ?? ""}`} role="img" aria-label={severity && t(`severity.${severity}`)} title={severity && t(`severity.${severity}`)} />
        <span className="tline-name" title={title}>{number && <span className="mono">{number}</span>} {title}</span>
        <span className="tline-result">
          {number && <span className="tline-under"><span className="mono">{number}</span> · </span>}{when}<AnalysisState a={a} />
          {!!a.with?.length && <> · {t("investigation.case_same", { refs: a.with.join(", ") })}</>}
        </span>
      </button>
    </li>
  );
  return (
    <section className="panel case-picker">
      <ol className="tline">
        {inTimeOrder(investigated(analyses), kase.alarms).map(({ analysis: a, alarm }) => row(a, alarm?.severity, alarm?.first_event_at, a.ref, a.title,
          alarm && <span className="tline-under">{formatDay(alarm.first_event_at)} · </span>))}
        {row(own, kase.severity, undefined, kase.ref, kase.name ?? (shortName(kase.subjects) || caseName(kase)),
          <>{formatDay(kase.created_at)} {formatTime(kase.created_at)} · </>)}
      </ol>
    </section>
  );
}
