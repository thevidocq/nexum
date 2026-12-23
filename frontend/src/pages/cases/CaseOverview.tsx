import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Fragment, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { Alarm, Investigation } from "../../api/types";
import { useListAddress } from "../../components/listAddress";
import { SeverityLabel } from "../../components/AlarmBits";
import { useToast } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { type CaseAlarm, type CaseDetail, tacticLabel } from "./api";
import { formatShort, formatSpan } from "./name";
import { MergeProposals } from "./MergeProposals";
import { staleCase } from "./staleCase";

/** A case at a glance: what happened (summary, tactics in time order, window, products), the chain (its alarms in time
 *  order with their role, the duplicates under the alarm they repeat, what the approval of the verdict does), and the
 *  entities of all its alarms. */
export function CaseOverview({ kase, lead, canWrite, runs }: {
  kase: CaseDetail; lead: Alarm; canWrite: boolean; runs?: Investigation[];
}) {
  const { t } = useTranslation();
  const verdict = runs?.find((r) => r.status === "succeeded" && r.result?.verdict)?.result?.verdict;
  const chain = kase.alarms.filter((a) => !a.duplicate_of);
  const dupsOf = (id: string) => kase.alarms.filter((a) => a.duplicate_of?.id === id);
  const span = formatSpan(kase.first_event_at, kase.last_event_at);
  const refs = chain.map((a) => a.ref ?? "—").join(", ");
  const dupRefs = kase.alarms.filter((a) => a.duplicate_of).map((a) => a.ref ?? "—").join(", ");
  const confirmedRefs = chain.filter((a) => a.case_status !== "to_verify" || a.id === kase.lead_alarm_id)
    .map((a) => a.ref ?? "—").join(", ");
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
          <Row label={t("cases.on_approval")}>{kase.to_verify > 0 ? t("cases.on_approval_to_verify", { refs: confirmedRefs })
            : dupRefs ? t("cases.on_approval_text_dups", { refs, dups: dupRefs }) : t("cases.on_approval_text", { refs })}</Row>
        </div>
      </div>

      <div className="pgroup">
        <h3 className="pgroup-h">{t("cases.alarms_title")}
          <span>{kase.duplicate_count ? `${kase.alarm_count} ${t("cases.plus_duplicates", { count: kase.duplicate_count })}`
            : kase.alarm_count}</span>
        </h3>
        <table className="case-tbl case-alarms">
          <colgroup><col style={{ width: 100 }} /><col style={{ width: 70 }} /><col /><col style={{ width: 150 }} />
            <col style={{ width: 190 }} /><col style={{ width: 120 }} />{canWrite && <col style={{ width: 64 }} />}</colgroup>
          <thead><tr>
            <th>{t("cases.col_time")}</th><th>{t("alarms.col_id")}</th><th>{t("cases.col_role")}</th>
            <th>{t("cases.col_tactic")}</th><th>{t("cases.col_severity_state")}</th><th>{t("cases.col_in_case")}</th>
            {canWrite && <th />}
          </tr></thead>
          <tbody>
            {chain.map((a) => (
              <Fragment key={a.id}>
                <ChainRow kase={kase} alarm={a} canWrite={canWrite} lead={a.id === kase.lead_alarm_id} />
                {dupsOf(a.id).map((d) => (
                  <tr key={d.id} className="dup">
                    <td />
                    <td className="m"><Link to={`/alarms/${d.id}`}>{d.ref ?? "—"}</Link></td>
                    <td className="t">{t("cases.duplicate_line", { ref: a.ref ?? "—", time: formatShort(d.first_event_at) })}</td>
                    <td />
                    <td>{d.state === "closed" ? t(`outcome.${d.outcome ?? "duplicate"}`) : t("cases.closes_on_approval")}</td>
                    <td />
                    {canWrite && <td />}
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>

      <div className="pgroup">
        <h3 className="pgroup-h">{t("alarm.involved_entities")}<span>{kase.entities.length}</span></h3>
        <table className="case-tbl case-ents">
          <colgroup><col style={{ width: 150 }} /><col /><col style={{ width: 170 }} /><col style={{ width: 170 }} /></colgroup>
          <thead><tr><th>{t("cases.col_type")}</th><th>{t("cases.col_value")}</th><th>{t("cases.col_alarms")}</th>
            <th>{t("cases.col_duplicates")}</th></tr></thead>
          <tbody>
            {kase.entities.map((e) => (
              <tr key={`${e.type}:${e.value}`}>
                <td className="muted">{t(`entity.${e.type}`, { defaultValue: e.type })}</td>
                <td className="m strong">{e.value}</td>
                <td className="m">{e.alarms.join(", ") || "—"}</td>
                <td className="m muted">{e.duplicates.join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ChainRow({ kase, alarm: a, canWrite, lead }: { kase: CaseDetail; alarm: CaseAlarm; canWrite: boolean; lead: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const listAddress = useListAddress();
  const detach = useMutation({
    mutationFn: () => api.post<{ dissolved?: boolean }>(`/api/v1/cases/${kase.id}/alarms/${a.id}/detach`, { version: kase.version }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["cases"] });
      void qc.invalidateQueries({ queryKey: ["case-counts"] });
      if (r.dissolved) navigate(listAddress("/cases")); else void qc.invalidateQueries({ queryKey: ["case", kase.id] });
    },
    onError: (e) => { toast.error(e); staleCase(qc, e, kase.id); },
  });
  return (
    <tr>
      <td className="m">{formatShort(a.first_event_at)}</td>
      <td className="m"><Link to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link></td>
      <td><Link className="strong" to={`/alarms/${a.id}`}>{a.title}</Link>
        {a.role && <div className="why">{a.role}</div>}</td>
      <td>{a.mitre_tactics.map(tacticLabel).join(", ") || "—"}</td>
      <td><SeverityLabel severity={a.severity} /> · {t(`state.${a.state}`)}</td>
      <td>{lead ? t("cases.lead") : t(`cases.member_${a.case_status ?? "confirmed"}`)}</td>
      {canWrite && <td>{a.state !== "closed" && (
        <button type="button" className="link-btn" disabled={detach.isPending} onClick={() => detach.mutate()}>{t("cases.detach")}</button>
      )}</td>}
    </tr>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className="kv-row"><span className="k">{label}</span><span className="v">{children}</span></div>;
}
