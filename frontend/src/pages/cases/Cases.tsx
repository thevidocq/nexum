import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import { SeverityLabel } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { SelectFilter } from "../../components/FilterMenu";
import { useAuth } from "../../auth/AuthContext";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AiVerdictCell } from "../alarms/AiVerdictCell";
import { type CaseItem, type CaseView, tacticLabel } from "./api";
import { useCaseName } from "./name";

// To verify comes from grouping at arrival (no AI needed); the other decisions come from the lead's investigation.
const DECIDE: CaseView[] = ["awaiting", "needs_analyst", "running"];
const WORK: CaseView[] = ["to_verify", "open", "mine", "all"];
const REFRESH_MS = 30_000;

/** Cases: the alarms of one threat, grouped at arrival or linked by the investigation, by view (to verify; what waits
 *  for a decision, by the lead alarm's investigation; the open ones; mine; all). Each row: the case's name from its
 *  entities, its organization, alarms and tactics in time order, its composition (to verify or confirmed), then the
 *  lead alarm's verdict, state and owner. */
export function Cases() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const navigate = useNavigate();
  const caseName = useCaseName();
  const [params, setParams] = useSearchParams();
  const view = (params.get("view") as CaseView) || "open";
  const withAi = can("ai.use");
  const list = useQuery({ queryKey: ["cases", view], refetchInterval: REFRESH_MS,
    queryFn: () => api.get<CaseItem[]>(`/api/v1/cases?view=${view}`) });
  const counts = useQuery({ queryKey: ["case-counts"], refetchInterval: REFRESH_MS,
    queryFn: () => api.get<Record<string, number>>("/api/v1/cases/counts") });
  const rows = list.data ?? [];
  const groups: [string, CaseView[]][] = [...(withAi ? [["decide", DECIDE] as [string, CaseView[]]] : []), ["work", WORK]];
  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("cases.title")} />
      <section className="panel" style={{ overflow: "visible" }}>
        <div className="toolbar">
          <SelectFilter<CaseView> label={t("alarms.view")} strong value={view} onChange={(v) => setParams(v === "open" ? {} : { view: v })}
            options={groups.flatMap(([g, views]) => views.map((v) => ({ value: v, label: t(v === "to_verify" ? "cases.view_to_verify" : `alarms.view_${v}`),
              count: v === "all" ? undefined : counts.data?.[v], group: t(`alarms.view_group_${g}`) })))} />
        </div>
        <ErrorAlert error={list.error} />
        <div className="table-wrap">
          <table className="tbl queue">
            <colgroup><col className="c-sev" /><col className="c-id" /><col /><col className="c-composition" />{withAi && <col className="c-ai" />}
              <col className="c-state" /><col className="c-owner" /><col className="c-age" /></colgroup>
            <thead><tr>
              <th>{t("alarm.severity")}</th><th>{t("alarms.col_id")}</th><th>{t("cases.col_case")}</th>
              <th>{t("cases.col_composition")}</th>
              {withAi && <th>{t("alarms.col_ai_verdict")}</th>}<th>{t("alarm.state")}</th><th>{t("alarm.owner")}</th>
              <th style={{ textAlign: "right" }}>{t("alarm.age")}</th>
            </tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className={`clickable sev-row ${c.severity}`} onClick={() => navigate(`/cases/${c.id}`)}>
                  <td><SeverityLabel severity={c.severity} /></td>
                  <td className="mono">{c.ref}</td>
                  <td className="alarm-cell">
                    <a className="alarm-title" href={`/cases/${c.id}`} onClick={(e) => e.preventDefault()}>{caseName(c.subjects)}</a>
                    <div className="alarm-sub wrap">
                      {c.organization}<span className="sep">·</span>
                      {c.duplicate_count ? `${t("cases.alarms_n", { count: c.alarm_count })}, ${t("cases.duplicates_n", { count: c.duplicate_count })}`
                        : t("cases.alarms_n", { count: c.alarm_count })}
                      {c.tactics.length > 0 && <><span className="sep">·</span>{c.tactics.map(tacticLabel).join(" → ")}</>}
                    </div>
                  </td>
                  <td>{c.to_verify > 0 ? t("cases.composition_to_verify", { count: c.to_verify, total: c.alarm_count })
                    : t(`cases.status_${c.status}`)}</td>
                  {withAi && <AiVerdictCell inv={c.lead?.investigation ?? null} />}
                  <td>{c.lead ? t(`state.${c.lead.state}`) : "—"}</td>
                  <td className={c.lead?.owner ? "" : "unassigned"}>{c.lead?.owner?.name ?? t("alarm.unassigned")}</td>
                  <td className="mono muted" style={{ textAlign: "right" }} title={formatDateTime(c.created_at)}>{formatRelative(c.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!list.isLoading && rows.length === 0 && <div className="empty">{t(view === "all" ? "cases.empty_all" : "cases.empty")}</div>}
        </div>
      </section>
    </>
  );
}
