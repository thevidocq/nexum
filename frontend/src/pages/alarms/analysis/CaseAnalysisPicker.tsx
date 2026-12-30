import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { CaseAnalysis, Severity } from "../../../api/types";
import type { CaseDetail } from "../../cases/api";
import { formatDay, formatTime } from "../../../i18n";
import { useShortCaseName } from "../../cases/name";
import { TimelineMark } from "../../cases/TimelineMark";
import { AnalysisState, investigated } from "../investigation/CaseAnalyses";
import { analysisGoing, analysisText } from "../../cases/analysed";
import { notAnalysed, withCase } from "./order";

/** The analyses of a case on the analysis page, as the timeline of its overview: its alarms by the time of their events
 *  and, where it was created, the case, each with its icon, the severity before the alarm's name; each with where its analysis is. The one
 *  chosen is shown under it. An alarm with no analysis of its own is listed with why, and opens nothing. */
export function CaseAnalysisPicker({ kase, analyses, own, chosen, onChoose }: {
  kase: CaseDetail; analyses: CaseAnalysis[];
  /** The case's own investigation. */
  own: CaseAnalysis & { run_id: string }; chosen: string; onChoose: (runId: string) => void;
}) {
  const { t } = useTranslation();
  const caseName = useShortCaseName();
  const lines = [...investigated(analyses), ...notAnalysed(kase.alarms, analyses).map((a) => ({ alarm_id: a.id, run_id: null, without: a }))];
  return (
    <section className="panel case-picker">
      <ol className="tline">
        {withCase(lines, kase.alarms, kase.created_at).map((line) => {
          const a = line?.analysis ?? own;
          const alarm = line?.alarm;
          const at = line ? alarm?.first_event_at : kase.created_at;
          if ("without" in a) {
            const here = analysisGoing(a.without, analyses).own;
            return (
              <li key={a.alarm_id}>
                <div className="tline-row">
                  <Told at={at} name={a.without.ref} title={a.without.title} severity={a.without.severity}>
                    {here ? <AnalysisState a={here} /> : analysisText(a.without, t)}
                  </Told>
                </div>
              </li>
            );
          }
          return (
            <li key={a.run_id}>
              <button type="button" className="tline-row" aria-pressed={a.run_id === chosen} onClick={() => onChoose(a.run_id)}>
                <Told at={at} name={line ? a.ref : kase.ref} title={line ? a.title : caseName(kase)} severity={alarm?.severity} kase={!line}>
                  <AnalysisState a={a} />
                  {!!a.with?.length && <> · {t("investigation.case_same", { refs: a.with.join(", ") })}</>}
                </Told>
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** What a line says: when, what it is, its number and name, then where its analysis is. */
function Told({ at, name, title, severity, kase, children }: {
  at?: string; name: string | null; title: string; severity?: Severity; kase?: boolean; children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <>
      <span className="tline-at">{at && <><span className="tline-day">{formatDay(at)} </span>{formatTime(at)}</>}</span>
      <TimelineMark kase={kase} />
      <span className="tline-name" title={title}>{name && <span className="mono">{name}</span>} {severity && `${t(`severity.${severity}`)} - `}{title}</span>
      <span className="tline-result">
        {name && <span className="tline-under"><span className="mono">{name}</span> · </span>}
        {at && <span className="tline-under">{formatDay(at)} · </span>}{children}
      </span>
    </>
  );
}
