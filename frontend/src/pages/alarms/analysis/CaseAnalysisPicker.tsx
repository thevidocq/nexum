import { useTranslation } from "react-i18next";
import type { CaseAnalysis } from "../../../api/types";
import type { CaseDetail } from "../../cases/api";
import { formatDay, formatTime } from "../../../i18n";
import { useShortCaseName } from "../../cases/name";
import { TimelineMark } from "../../cases/TimelineMark";
import { AnalysisState, investigated } from "../investigation/CaseAnalyses";
import { withCase } from "./order";

/** The analyses of a case on the analysis page, as the timeline of its overview: its alarms by the time of their events
 *  and, where it was created, the case, each with its icon, the severity before the alarm's name; each with where its analysis is. The one
 *  chosen is shown under it. */
export function CaseAnalysisPicker({ kase, analyses, own, chosen, onChoose }: {
  kase: CaseDetail; analyses: CaseAnalysis[];
  /** The case's own investigation. */
  own: CaseAnalysis & { run_id: string }; chosen: string; onChoose: (runId: string) => void;
}) {
  const { t } = useTranslation();
  const caseName = useShortCaseName();
  return (
    <section className="panel case-picker">
      <ol className="tline">
        {withCase(investigated(analyses), kase.alarms, kase.created_at).map((line) => {
          const a = line?.analysis ?? own;
          const at = line ? line.alarm?.first_event_at : kase.created_at;
          const ref = line ? a.ref : kase.ref;
          const title = line ? a.title : caseName(kase);
          return (
            <li key={a.run_id}>
              <button type="button" className="tline-row" aria-pressed={a.run_id === chosen} onClick={() => onChoose(a.run_id)}>
                <span className="tline-at">{at && <><span className="tline-day">{formatDay(at)} </span>{formatTime(at)}</>}</span>
                <TimelineMark kase={!line} />
                <span className="tline-name" title={title}>{ref && <span className="mono">{ref}</span>} {line?.alarm && `${t(`severity.${line.alarm.severity}`)} - `}{title}</span>
                <span className="tline-result">
                  {ref && <span className="tline-under"><span className="mono">{ref}</span> · </span>}
                  {at && <span className="tline-under">{formatDay(at)} · </span>}<AnalysisState a={a} />
                  {!!a.with?.length && <> · {t("investigation.case_same", { refs: a.with.join(", ") })}</>}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
