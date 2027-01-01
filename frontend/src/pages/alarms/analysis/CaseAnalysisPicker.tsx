import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";
import type { CaseAnalysis, Severity } from "../../../api/types";
import type { CaseDetail } from "../../cases/api";
import { formatDay, formatTime } from "../../../i18n";
import { useShortCaseName } from "../../cases/name";
import { TimelineMark } from "../../cases/TimelineMark";
import { AnalysisState, AssessedWith, investigated } from "../investigation/CaseAnalyses";
import { analysisIn, analysisText, isAnalysed } from "../../cases/analysed";
import { assessedWithAnother, byTheCase, notAnalysed, withCase } from "./order";

/** The analyses of a case on the analysis page, as the timeline of its overview: its alarms by the time of their events
 *  and, where it was created, the case, each with its icon, the severity before the alarm's name; each with where its analysis is. The one
 *  chosen is shown under it. An alarm assessed with another one has its line too, which opens the analysis they share;
 *  so has one that the case's investigation assesses itself, which opens that. One nobody analysed says so, and opens nothing. */
export function CaseAnalysisPicker({ kase, analyses, busy, own, chosen, onChoose }: {
  kase: CaseDetail;
  /** Of the case's investigation: every alarm, those it assesses itself included. */
  analyses: CaseAnalysis[]; busy: boolean;
  /** The case's own investigation. */
  own: CaseAnalysis & { run_id: string }; chosen: string; onChoose: (runId: string) => void;
}) {
  const { t } = useTranslation();
  const caseName = useShortCaseName();
  // Several lines may open one analysis: the line marked is the one selected, and until then that of the analysis shown.
  const [picked, pick] = useState<{ line: string; run: string }>();
  const opens = (line: string, run: string, its = true) => ({
    type: "button" as const, className: "tline-row", "aria-pressed": picked?.run === chosen ? picked.line === line : its && run === chosen,
    onClick: () => { pick({ line, run }); onChoose(run); },
  });
  const made = investigated(analyses);
  const lines = [...made, ...assessedWithAnother(kase.alarms, made).map(({ alarm, by }) => ({ alarm_id: alarm.id, run_id: by.run_id, shared: alarm, by })),
    ...notAnalysed(kase.alarms, analyses).map((a) => ({ alarm_id: a.id, run_id: null, without: a }))];
  return (
    <section className="panel case-picker">
      <ol className="tline">
        {withCase(lines, kase.alarms, kase.created_at).map((line) => {
          const a = line?.analysis ?? own;
          const alarm = line?.alarm;
          const at = line ? alarm?.first_event_at : kase.created_at;
          if ("without" in a) {
            const { own: here, withRef, going } = analysisIn(a.without, analyses, busy);
            const told = (
              <Told at={at} name={a.without.ref} title={a.without.title} severity={a.without.severity}>
                {here ? <AnalysisState a={here} /> : withRef && !isAnalysed(a.without) ? <AssessedWith refName={withRef} going={going} /> : analysisText(a.without, t)}
              </Told>
            );
            return (
              <li key={a.alarm_id}>
                {byTheCase(a.without, analyses) ? <button {...opens(a.alarm_id, own.run_id, false)}>{told}</button> : <div className="tline-row">{told}</div>}
              </li>
            );
          }
          if ("shared" in a) {
            return (
              <li key={a.alarm_id}>
                <button {...opens(a.alarm_id, a.run_id, false)}>
                  <Told at={at} name={a.shared.ref} title={a.shared.title} severity={a.shared.severity}>
                    <AssessedWith refName={a.by.ref ?? a.by.title} going={busy && a.by.status === "running"} />
                  </Told>
                </button>
              </li>
            );
          }
          return (
            <li key={a.run_id}>
              <button {...opens(line ? a.alarm_id : "case", a.run_id)}>
                <Told at={at} name={line ? a.ref : kase.ref} title={line ? a.title : caseName(kase)} severity={alarm?.severity} kase={!line}>
                  <AnalysisState a={a} />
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
