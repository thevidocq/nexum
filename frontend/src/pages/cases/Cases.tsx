import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import { SeverityLabel } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { MultiFilter, SelectFilter } from "../../components/FilterMenu";
import { OrganizationFilter } from "../../components/OrganizationFilter";
import { useAuth } from "../../auth/AuthContext";
import { useState } from "react";
import { SeverityLabel as _SL } from "../../components/AlarmBits";
import { TimeRangePicker } from "../../components/TimeRangePicker";
import { bounds } from "../../components/timeRange";
import { CasesTrend } from "./CasesTrend";
import { PoolManager } from "../../components/PoolManager";
import { useRememberList } from "../../components/listAddress";
import { organizationQuery, useOrgPools, type OrgPool } from "../../components/pools";
import type { Organization, Severity } from "../../api/types";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AiVerdictCell } from "../alarms/AiVerdictCell";
import { type CaseItem, type CaseView, tacticLabel } from "./api";

const SEVERITIES: Severity[] = ["critical", "high", "medium", "low"];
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
  useRememberList("/cases");
  const view = (params.get("view") as CaseView) || "open";
  const severity = (params.get("severity")?.split(",").filter(Boolean) ?? []) as Severity[];
  const organization = params.get("organization_id") ?? "";
  const poolId = params.get("pool") ?? "";
  const [poolEdit, setPoolEdit] = useState<OrgPool | "new" | null>(null);
  const time = params.get("time") ?? "";
  const [search, setSearch] = useState(params.get("q") ?? "");
  const update = (patch: Record<string, string | string[] | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v == null || v === "" || (Array.isArray(v) && v.length === 0)) next.delete(k);
      else next.set(k, Array.isArray(v) ? v.join(",") : v);
    }
    setParams(next, { replace: true });
  };
  const organizations = useQuery({ queryKey: ["organizations"], enabled: can("organization.read"),
    queryFn: () => api.get<Organization[]>("/api/v1/organizations") });
  const pools = useOrgPools(poolId, () => update({ pool: null }));
  const withAi = can("ai.use");
  const list = useQuery({ queryKey: ["cases", view, severity.join(","), organization, pools.organizationIds.join(","), time, params.get("q") ?? ""],
    enabled: pools.ready, refetchInterval: REFRESH_MS,
    queryFn: () => {
      const b = bounds(time);
      const qs = new URLSearchParams([["view", view], ...(organization ? [["organization_id", organization]] : []),
        ...(params.get("q") ? [["q", params.get("q")!]] : []), ...(b.from ? [["from", b.from]] : []), ...(b.to ? [["to", b.to]] : [])]);
      for (const sv of severity) qs.append("severity", sv);
      for (const id of pools.organizationIds) qs.append("organization_id", id);
      return api.get<CaseItem[]>(`/api/v1/cases?${qs.toString()}`);
    } });
  const orgIds = organization ? [organization] : pools.organizationIds;
  const counts = useQuery({ queryKey: ["case-counts", orgIds], enabled: pools.ready, refetchInterval: REFRESH_MS,
    queryFn: () => api.get<Record<string, number>>(`/api/v1/cases/counts${organizationQuery(orgIds)}`) });
  const rows = list.data ?? [];
  const groups: [string, CaseView[]][] = [...(withAi ? [["decide", DECIDE] as [string, CaseView[]]] : []), ["work", WORK]];
  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("cases.title")} />
      <CasesTrend organizationIds={orgIds} ready={pools.ready} refreshMs={REFRESH_MS} />
      <section className="panel" style={{ overflow: "visible" }}>
        <div className="toolbar has-search" style={{ flexWrap: "wrap", rowGap: 8 }}>
          <SelectFilter<CaseView> label={t("alarms.view")} strong value={view} onChange={(v) => update({ view: v === "open" ? null : v })}
            options={groups.flatMap(([g, views]) => views.map((v) => ({ value: v, label: t(v === "to_verify" ? "cases.view_to_verify" : `alarms.view_${v}`),
              count: v === "all" ? undefined : counts.data?.[v], group: t(`alarms.view_group_${g}`) })))} />
          <span className="divider" aria-hidden="true" />
          <MultiFilter<Severity> label={t("alarm.severity")} values={severity} onChange={(v) => update({ severity: v })}
            allLabel={t("alarms.all_severities")} onlyLabel={t("alarms.only_this")}
            options={SEVERITIES.map((sv) => ({ value: sv, label: <_SL severity={sv} />, short: t(`severity.${sv}`) }))} />
          <OrganizationFilter organizations={organizations.data ?? []} pools={pools.pools} orgId={organization} poolId={poolId}
            onAll={() => update({ organization_id: null, pool: null })}
            onOrg={(id) => update({ organization_id: id, pool: null })}
            onPool={(id) => update({ pool: id, organization_id: null })}
            onNewPool={() => setPoolEdit("new")} onEditPool={(pp) => setPoolEdit(pp)} />
        </div>
        <div className="toolbar-search">
          <form onSubmit={(e) => { e.preventDefault(); update({ q: search.trim() || null }); }}>
            <input className="input" type="search" value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder={t("cases.search")} aria-label={t("cases.search")} />
          </form>
          <TimeRangePicker value={time} onChange={(v) => update({ time: v || null })} />
        </div>
        <ErrorAlert error={list.error ?? pools.error} />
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
          {!list.isPending && rows.length === 0 && <div className="empty">{t(view === "all" ? "cases.empty_all" : "cases.empty")}</div>}
        </div>
      </section>
      <PoolManager edit={poolEdit} activeId={poolId} organizations={organizations.data ?? []} onClose={() => setPoolEdit(null)}
        onSelect={(id) => update({ pool: id, organization_id: null })} />
    </>
  );
}
