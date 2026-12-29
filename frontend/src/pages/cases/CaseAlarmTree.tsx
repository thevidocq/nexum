import { Fragment } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { SEVERITIES, SeverityLabel } from "../../components/AlarmBits";
import { Tree, TreeNode } from "../../components/Tree";
import { usePhone } from "../../components/usePhone";
import { type CaseAlarm, type CaseDetail, tacticLabel } from "./api";
import { phases } from "./chain";
import { analysisText, isAnalysed } from "./analysed";
import { formatShort } from "./name";
import { useDetach } from "./useDetach";

/** Up to this many alarms every phase is open at first; more, only the first one. */
const ALL_OPEN = 10;

/** The case's alarms as a tree: phase of the attack › alarms (the same ones together) › role and duplicates. */
export function CaseAlarmTree({ kase, canWrite }: { kase: CaseDetail; canWrite: boolean }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const { phases: list, elsewhere } = phases(kase);
  const node = (a: CaseAlarm, grouped = false) => <AlarmNode key={a.id} kase={kase} alarm={a} canWrite={canWrite} grouped={grouped} />;
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("cases.alarms_title")}
        <span>{kase.duplicate_count ? `${kase.alarm_count} ${t("cases.plus_duplicates", { count: kase.duplicate_count })}` : kase.alarm_count}</span>
      </h3>
      <div className="tree-head" aria-hidden="true">
        <span className="tree-name">{t("cases.col_phase")}</span><span className="tree-ai">{t("cases.col_analysis")}</span><span className="tree-time">{t("cases.col_time")}</span>
        {canWrite && <span className="tree-act" />}
      </div>
      <Tree>
        {list.map((p, i) => {
          const name = p.tactic ? tacticLabel(p.tactic) : t("cases.no_tactic");
          return (
            <TreeNode key={p.tactic} name={name} open={i === 0 || kase.alarm_count <= ALL_OPEN} className="top" row={<>
              <span className="tree-name strong">{name}</span><Count alarms={p.alarms} />
              <span className="tree-time">{formatShort(p.alarms[0].first_event_at)}</span>{canWrite && <span className="tree-act" />}</>}>
              {p.groups.map((g) => g.alarms.length === 1 ? node(g.alarms[0]) : (
                <TreeNode key={g.title} name={g.title} row={<>
                  <SeverityLabel severity={SEVERITIES.find((s) => g.alarms.some((a) => a.severity === s)) ?? g.alarms[0].severity} />
                  <span className="tree-name strong" title={g.title}>{g.title}</span>
                  {phone ? <span className="tree-count">{g.alarms.length}</span> : <Count alarms={g.alarms} />}
                  <span className="tree-time">{formatShort(g.alarms[0].first_event_at)}</span>{canWrite && <span className="tree-act" />}</>}>
                  {g.alarms.map((a) => node(a, true))}
                </TreeNode>
              ))}
            </TreeNode>
          );
        })}
        {elsewhere.map((x) => (
          <TreeNode key={x.tactic} name={tacticLabel(x.tactic)} className="top" row={<span className="tree-name">
            <span className="strong">{tacticLabel(x.tactic)}</span><span className="tree-count"> · {t("cases.tactic_in", { count: x.alarms.length })}{" "}
              {x.alarms.map((a, i) => <Fragment key={a.id}>{i > 0 && ", "}<Link className="mono" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link></Fragment>)}</span></span>} />
        ))}
      </Tree>
    </div>
  );
}

/** How many alarms, and how many of them have been analysed. */
function Count({ alarms }: { alarms: CaseAlarm[] }) {
  const { t } = useTranslation();
  return <span className="tree-count">{t("cases.alarms_n", { count: alarms.length })} · <b>{t("cases.n_analysed", { count: alarms.filter(isAnalysed).length })}</b></span>;
}

/** An alarm with what its analysis found; under it, its role in the chain, its state, whether it is confirmed in the case, and its
 *  duplicates; on a phone also what the columns hold. */
function AlarmNode({ kase, alarm: a, canWrite, grouped }: { kase: CaseDetail; alarm: CaseAlarm; canWrite: boolean; grouped: boolean }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const { busy, detach } = useDetach(kase);
  const dups = kase.alarms.filter((d) => d.duplicate_of?.id === a.id);
  const others = a.mitre_tactics.slice(1).map(tacticLabel).join(", ");
  const inCase = a.id === kase.main_alarm_id && kase.investigation?.status === "succeeded" ? t(kase.investigation.outcome === "true_positive_malicious" ? "cases.main_threat" : "cases.main_alarm") : t(`cases.member_${a.case_status ?? "confirmed"}`);
  const time = formatShort(a.first_event_at);
  const takeOut = canWrite && a.state !== "closed" && (
    <button type="button" className="link-btn" disabled={busy} onClick={() => detach.mutate(a.id)}>{t("cases.detach")}</button>
  );
  return (
    <TreeNode name={`${a.ref ?? ""} ${a.title}`.trim()} row={<>
      <SeverityLabel severity={a.severity} />
      <Link className="mono tree-id" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link>
      <span className="tree-name">
        {!grouped ? <Link className="strong" to={`/alarms/${a.id}`} title={a.title}>{a.title}</Link> : phone && <span className="muted">{time}</span>}
        {others && <span className="tree-count">{grouped && !phone ? "" : " · "}{t("cases.also_tactics", { tactics: others })}</span>}
      </span>
      {dups.length > 0 && <span className="tree-dups">{t("cases.plus_duplicates", { count: dups.length })}</span>}
      <span className="tree-ai" title={analysisText(a, t)}>{analysisText(a, t)}</span>
      <span className="tree-time">{time}</span>
      {canWrite && <span className="tree-act">{takeOut}</span>}
    </>}>
      <>
        <li className="tree-note">
          {a.role && <p>{a.role}</p>}
          {phone && <p>{t("cases.col_analysis")}: {analysisText(a, t)}</p>}
          <p className="muted">{t("alarm.state")}: {t(`state.${a.state}`)} · {t("cases.col_in_case")}: {inCase}{phone && <> · {time}{takeOut && <> · {takeOut}</>}</>}</p>
        </li>
        {dups.map((d) => (
          <TreeNode key={d.id} name={d.ref ?? ""} className="dup" row={<>
            <Link className="mono tree-id" to={`/alarms/${d.id}`}>{d.ref ?? "—"}</Link>
            <span className="tree-name">{t("outcome.duplicate")}{phone ? "" : ` · ${d.state === "closed" ? t("state.closed") : t("cases.closes_on_approval")}`}</span>
            <span className="tree-time">{formatShort(d.first_event_at)}</span>{canWrite && <span className="tree-act" />}</>} />
        ))}
      </>
    </TreeNode>
  );
}
