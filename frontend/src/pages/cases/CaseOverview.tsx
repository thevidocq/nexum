import { Fragment, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { Alarm, Investigation } from "../../api/types";
import { formatDateTime } from "../../i18n";
import { type CaseAlarm, type CaseDetail, tacticLabel } from "./api";
import { CaseAlarmTree } from "./CaseAlarmTree";
import { alreadyConfirmed } from "./CaseComposition";
import { CaseEntityTree } from "./CaseEntityTree";
import { formatSpan } from "./name";
import { MergeProposals } from "./MergeProposals";

/** References named in the line on what the approval does. */
const REFS = 6;

/** A case at a glance: what happened (summary, tactics in time order, window, products), and
 *  what the approval of the verdict does, then its alarms and its entities, each as a tree. */
export function CaseOverview({ kase, lead, canWrite, runs }: {
  kase: CaseDetail; lead: Alarm; canWrite: boolean; runs?: Investigation[];
}) {
  const { t } = useTranslation();
  const verdict = runs?.find((r) => r.status === "succeeded" && r.result?.verdict)?.result?.verdict;
  const chain = kase.alarms.filter((a) => !a.duplicate_of);
  // The first references and how many more: a large case has dozens.
  const refsOf = (alarms: CaseAlarm[]) => {
    const all = alarms.map((a) => a.ref ?? "—");
    return all.length <= REFS + 1 ? all.join(", ") : t("cases.refs_more", { refs: all.slice(0, REFS).join(", "), count: all.length - REFS });
  };
  const span = formatSpan(kase.first_event_at, kase.last_event_at);
  const updates = new Set([kase.lead_alarm_id, ...(kase.alarms.some((a) => a.state !== "closed") ? alreadyConfirmed(kase)
    // Closed with the approval: every alarm confirmed in it had the verdict.
    : kase.alarms.filter((a) => !a.duplicate_of && a.case_status === "confirmed")).map((a) => a.id)]);
  const refs = refsOf(chain.filter((a) => updates.has(a.id)));
  const dupRefs = refsOf(kase.alarms.filter((a) => a.duplicate_of));
  return (
    <section className="panel overview-card">
      {kase.merge_proposals.length > 0 && <MergeProposals kase={kase} canWrite={canWrite} />}
      <div className="pgroup">
        <h3 className="pgroup-h">{t("cases.summary")}</h3>
        {(verdict?.summary || lead.description) && <p className="ov-lead">{verdict?.summary || lead.description}</p>}
        <div className="kv-rows facts">
          <Row label={t("cases.tactics")}>
            {kase.tactics.length ? <span className="chips">{kase.tactics.map((x, i) => (
              <Fragment key={x}>{i > 0 && <span className="muted"> → </span>}<span className="chip mono">{tacticLabel(x)}</span></Fragment>
            ))}</span> : "—"}
          </Row>
          <Row label={t("alarm.event_window")}>
            <span className="mono">{formatDateTime(kase.first_event_at)} → {formatDateTime(kase.last_event_at)}</span>
            {span && <span className="muted"> · {span}</span>}
          </Row>
          {kase.products.length > 0 && <Row label={t("alarm.products")}>{kase.products.join(", ")}</Row>}
          <Row label={t("cases.on_approval")}>{kase.to_verify > 0 ? t("cases.on_approval_to_verify", { refs })
            : dupRefs ? t("cases.on_approval_text_dups", { refs, dups: dupRefs }) : t("cases.on_approval_text", { refs })}</Row>
        </div>
      </div>

      <CaseAlarmTree kase={kase} canWrite={canWrite} />
      <CaseEntityTree kase={kase} />
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className="kv-row"><span className="k">{label}</span><span className="v">{children}</span></div>;
}
