import { type ReactNode, type MouseEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { SEVERITIES } from "../../components/AlarmBits";
import type { CaseAnalysis } from "../../api/types";
import { Icon } from "../../components/Icon";
import { AnalysisState, AssessedWith, Working } from "../alarms/investigation/CaseAnalyses";
import { TimelineMark } from "./TimelineMark";
import { analysisIn, analysisText, isAnalysed } from "./analysed";
import { type CaseAlarm, type CaseDetail, tacticLabel } from "./api";
import { timelineWithCase } from "./chain";
import { formatDay, formatTime } from "../../i18n";
import { useShortCaseName } from "./name";
import { useDetach } from "./useDetach";

/** The analyses of the latest investigation of the case, and whether it goes on. `run`: that investigation, and the alarm it is about. */
export interface Going { analyses: CaseAnalysis[]; busy: boolean; run?: { id: string; alarm_id: string } }

/** Up to this many lines are shown at first; the others on request. */
const SHOWN = 10;

/** The case's alarms in time order, one light line each: when, severity, number and title (the way to the alarm), what
 *  its analysis found or, while the case is investigated (`going`), where it is, with its place in the queue. The
 *  case has its own line where it was created, as in *Show analysis*. The rest of what the case knows of it opens under the line. */
export function CaseTimeline({ kase, canWrite, going }: { kase: CaseDetail; canWrite: boolean; going: Going }) {
  const { t } = useTranslation();
  const [all, setAll] = useState(false);
  const entries = timelineWithCase(kase);
  const shown = all ? entries : entries.filter((e, i) => !e || i < SHOWN || e.some((a) => analysisIn(a, going.analyses, going.busy).own?.status === "running"));
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("cases.findings_title")}
        <span>{kase.duplicate_count ? `${kase.alarm_count} ${t("cases.plus_duplicates", { count: kase.duplicate_count })}` : kase.alarm_count}</span>
      </h3>
      <ol className="tline">
        {shown.map((e) => !e ? <CaseLine key="case" kase={kase} run={going.run} /> : e.length === 1 ? <Entry key={e[0].id} kase={kase} alarm={e[0]} canWrite={canWrite} going={going} />
          : <Together key={e[0].id} kase={kase} alarms={e} canWrite={canWrite} going={going} />)}
      </ol>
      {shown.length < entries.length && (
        <button type="button" className="link-btn tline-all" onClick={() => setAll(true)}>{t("cases.show_all_alarms", { count: kase.alarm_count })}</button>
      )}
    </div>
  );
}

/** The case itself: when it was created, its number and name, where its investigation is. It opens *Show analysis*. */
function CaseLine({ kase, run }: { kase: CaseDetail; run: Going["run"] }) {
  const { t } = useTranslation();
  const name = useShortCaseName()(kase), at = kase.created_at;
  const line = (
    <>
      <span className="tline-at"><span className="tline-day">{formatDay(at)} </span>{formatTime(at)}</span>
      <TimelineMark kase />
      <span className="tline-name" title={name}><span className="mono">{kase.ref}</span> {name}</span>
      <span className="tline-result"><span className="tline-under"><span className="mono">{kase.ref}</span> · {formatDay(at)} · </span>
        {kase.investigation?.status === "running" ? <Working text={t("investigation.out_running")} /> : analysisText(kase, t)}</span>
    </>
  );
  return <li>{run ? <Link className="tline-row case" to={`/alarms/${run.alarm_id}/analysis?run=${run.id}&case=${kase.id}`}>{line}</Link> : <div className="tline-row case">{line}</div>}</li>;
}

/** A line of the timeline: a click anywhere but on a link or a button opens what is under it. */
function Line({ at, severity, name, title, number, result, children }: {
  at: string; severity: CaseAlarm["severity"]; name: string; title: ReactNode; number?: ReactNode; result: ReactNode; children: ReactNode;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const toggle = (e: MouseEvent) => { if (!(e.target as HTMLElement).closest("a, button")) setOpen(!open); };
  return (
    <li>
      <div className="tline-row" onClick={toggle}>
        <span className="tline-at"><span className="tline-day">{formatDay(at)} </span>{formatTime(at)}</span>
        <TimelineMark />
        <span className="tline-name">{number} {t(`severity.${severity}`)} - {title}</span>
        <span className="tline-result" title={t("cases.col_analysis")}><span className="tline-under">{number}{number && " · "}{formatDay(at)} · </span>{result}</span>
        <button type="button" className="tline-open" aria-expanded={open} onClick={() => setOpen(!open)}
          aria-label={t(open ? "common.collapse_name" : "common.expand_name", { name })}><Icon name="chevron" /></button>
      </div>
      {open && <div className="tline-more">{children}</div>}
    </li>
  );
}

function Entry({ kase, alarm: a, canWrite, going }: { kase: CaseDetail; alarm: CaseAlarm; canWrite: boolean; going: Going }) {
  const { t } = useTranslation();
  const { busy, detach } = useDetach(kase);
  const { own, withRef, going: now } = analysisIn(a, going.analyses, going.busy);
  const duplicates = kase.alarms.filter((d) => d.duplicate_of?.id === a.id);
  const main = a.id === kase.main_alarm_id && kase.investigation?.status === "succeeded";
  const closed = a.state === "closed" && kase.state !== "closed"; // of a closed case all are
  const facts = [
    `${t("alarm.severity")}: ${t(`severity.${a.severity}`)}`,
    ...(a.mitre_tactics.length ? [`${t("alarm.tactics")}: ${a.mitre_tactics.map(tacticLabel).join(", ")}`] : []),
    `${t("alarm.state")}: ${t(`state.${a.state}`)}`,
    `${t("cases.col_in_case")}: ${main ? t(kase.investigation?.outcome === "true_positive_malicious" ? "cases.main_threat" : "cases.main_alarm")
      : t(`cases.member_${a.case_status ?? "confirmed"}`)}`,
  ];
  return (
    <Line at={a.first_event_at} severity={a.severity} name={`${a.ref ?? ""} ${a.title}`.trim()} result={<>{own ? <AnalysisState a={own} /> : withRef && !isAnalysed(a) ? <AssessedWith refName={withRef} going={now} /> : analysisText(a, t)}{closed && ` · ${t("state.closed")}`}</>}
      number={<Link className="mono" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link>}
      title={<Link to={`/alarms/${a.id}`} title={a.title}>{a.title}</Link>}>
      {a.role && <p>{a.role}</p>}
      <p className="muted">{facts.join(" · ")}</p>
      {duplicates.length > 0 && <p className="muted">{t("cases.duplicates")}: {duplicates.map((d, i) => (
        <span key={d.id}>{i > 0 && ", "}<Link className="mono" to={`/alarms/${d.id}`}>{d.ref ?? "—"}</Link></span>))}
        {duplicates.some((d) => d.state !== "closed") && ` · ${t("cases.closes_on_approval")}`}</p>}
      {canWrite && a.state !== "closed" && (
        <p><button type="button" className="link-btn" disabled={busy} onClick={() => detach.mutate(a.id)}>{t("cases.detach")}</button></p>
      )}
    </Line>
  );
}

/** Alarms with the same title, one after the other: one line, that opens on each of them. */
function Together({ kase, alarms, canWrite, going }: { kase: CaseDetail; alarms: CaseAlarm[]; canWrite: boolean; going: Going }) {
  const { t } = useTranslation();
  const { title, first_event_at } = alarms[0];
  const now = alarms.map((a) => analysisIn(a, going.analyses, going.busy).own).filter((x) => x?.status === "running" || x?.status === "queued");
  const at = now.find((x) => x!.status === "running") ?? now[0];
  const count = t("cases.alarms_n", { count: alarms.length });
  return (
    <Line at={first_event_at} name={title} title={<span title={title}>{title}</span>}
      severity={SEVERITIES.find((s) => alarms.some((a) => a.severity === s)) ?? alarms[0].severity}
      result={<>{count} · {at ? <AnalysisState a={at} /> : t("cases.n_analysed", { count: alarms.filter(isAnalysed).length })}</>}>
      <ol className="tline">{alarms.map((a) => <Entry key={a.id} kase={kase} alarm={a} canWrite={canWrite} going={going} />)}</ol>
    </Line>
  );
}
