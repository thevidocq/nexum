import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/client";
import { SeverityLabel } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { useAuth } from "../../auth/AuthContext";
import { PageHead } from "../../layouts/Shell";
import { AiVerdictCell } from "../alarms/AiVerdictCell";
import type { CaseDetail as Detail, CaseItem } from "./api";

/** One case: its alarms in time order with their AI verdict, and the analyst's corrections: take an alarm out,
 *  merge another case of the same organization into this one. */
export function CaseDetail() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { can } = useAuth();
  const key = ["case", id];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<Detail>(`/api/v1/cases/${id}`) });
  const others = useQuery({ queryKey: ["cases", true], enabled: can("alarm.handle"),
    queryFn: () => api.get<CaseItem[]>("/api/v1/cases?all=true") });
  const [merging, setMerging] = useState("");
  const done = (out: Detail | { dissolved: true }) => {
    void qc.invalidateQueries({ queryKey: ["cases"] });
    if ("dissolved" in out) navigate("/cases");
    else qc.setQueryData(key, out);
  };
  const detach = useMutation({
    mutationFn: (alarmId: string) => api.post<Detail | { dissolved: true }>(`/api/v1/cases/${id}/alarms/${alarmId}/detach`, { version: q.data!.version }),
    onSuccess: done,
  });
  const merge = useMutation({
    mutationFn: (other: CaseItem) => api.post<Detail>(`/api/v1/cases/${id}/merge`, { version: q.data!.version, other_id: other.id, other_version: other.version }),
    onSuccess: (out) => { setMerging(""); done(out); },
  });
  const c = q.data;
  if (!c) return <><ErrorAlert error={q.error} />{q.isLoading && <div className="muted">{t("common.loading")}</div>}</>;
  const candidates = (others.data ?? []).filter((o) => o.id !== c.id && o.organization_id === c.organization_id);
  const canEdit = can("alarm.handle");

  return (
    <div className="alarm-page">
      <PageHead crumb={<><Link to="/cases">{t("cases.title")}</Link> / <span className="mono">{c.ref}</span></>} title={c.title}
        titleClass={`sev-mark ${c.severity}`}
        sub={<div className="meta-line"><span>{c.organization}</span><span>{t(`cases.reason_${c.reason}`)}{c.shared && <> · <span className="mono">{c.shared}</span></>}</span>
          <span>{t("cases.alarms_n", { count: c.alarm_count })}</span></div>} />
      <section className="panel">
        <div className="panel-head">{t("cases.alarms_title")}<span className="ph-right muted">{t("cases.alarms_hint")}</span></div>
        <ErrorAlert error={detach.error} />
        <table className="tbl queue">
          <colgroup><col className="c-sev" /><col className="c-id" /><col /><col className="c-ai" /><col style={{ width: 170 }} />{canEdit && <col style={{ width: 90 }} />}</colgroup>
          <thead><tr>
            <th>{t("alarm.severity")}</th><th>{t("alarms.col_id")}</th><th>{t("alarms.col_alarm")}</th><th>{t("alarms.col_ai_verdict")}</th>
            <th>{t("cases.col_created")}</th>{canEdit && <th />}
          </tr></thead>
          <tbody>
            {c.alarms.map((a) => (
              <tr key={a.id} className={`clickable sev-row ${a.severity}`} onClick={() => navigate(`/alarms/${a.id}`)}>
                <td><SeverityLabel severity={a.severity} /></td>
                <td className="mono">{a.ref ?? "—"}</td>
                <td className="alarm-cell">
                  <a className="alarm-title" href={`/alarms/${a.id}`} onClick={(e) => e.preventDefault()}>{a.title}</a>
                  <div className="alarm-sub">{a.rule_name && <>{a.rule_name}<span className="sep">·</span></>}{t(`state.${a.state}`)}{a.outcome && <> · {t(`outcome.${a.outcome}`)}</>}</div>
                </td>
                <AiVerdictCell inv={a.investigation} />
                <td className="mono muted">{formatDateTime(a.created_at)}</td>
                {canEdit && (
                  <td style={{ textAlign: "right" }}>
                    <button type="button" className="link-btn" disabled={detach.isPending}
                      onClick={(e) => { e.stopPropagation(); detach.mutate(a.id); }}>{t("cases.detach")}</button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {canEdit && candidates.length > 0 && (
        <section className="panel">
          <div className="panel-head">{t("cases.merge_title")}</div>
          <div className="inline-form">
            <select className="input" value={merging} onChange={(e) => setMerging(e.target.value)} aria-label={t("cases.merge_choose")}>
              <option value="">{t("cases.merge_choose")}</option>
              {candidates.map((o) => <option key={o.id} value={o.id}>{o.ref} · {o.title} ({t("cases.alarms_n", { count: o.alarm_count })})</option>)}
            </select>
            <button className="btn" type="button" disabled={!merging || merge.isPending}
              onClick={() => merge.mutate(candidates.find((o) => o.id === merging)!)}>{t("cases.merge")}</button>
          </div>
          <ErrorAlert error={merge.error} />
        </section>
      )}
    </div>
  );
}
