import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import { SEVERITIES, SeverityLabel, StateTag } from "../../components/AlarmBits";
import { BulkActions } from "../../components/BulkActions";
import { SelectAll, SelectRow, useSelection } from "../../components/RowSelection";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { FiltersApplied, ListFooter, ListUpdated, titleClick } from "../../components/ListParts";
import { MultiFilter, SelectFilter } from "../../components/FilterMenu";
import { DEFAULT_SORT, SortHeader } from "../../components/SortHeader";
import { OrganizationFilter } from "../../components/OrganizationFilter";
import { useAuth } from "../../auth/AuthContext";
import { useState } from "react";
import { TimeRangePicker } from "../../components/TimeRangePicker";
import { bounds } from "../../components/timeRange";
import { CasesTrend } from "./CasesTrend";
import { PoolManager } from "../../components/PoolManager";
import { useRememberList } from "../../components/listAddress";
import { useOrgPools, type OrgPool } from "../../components/pools";
import type { Connector, Organization, Severity } from "../../api/types";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AiVerdictCell } from "../alarms/AiVerdictCell";
import { type CaseItem, type CaseView, tacticLabel } from "./api";

import { useCaseName } from "./name";

// To verify comes from grouping at arrival (no AI needed); the other decisions come from the lead's investigation.
const DECIDE: CaseView[] = ["awaiting", "needs_analyst", "failed", "running"];
const WORK: CaseView[] = ["to_verify", "open", "mine"];
const REST: CaseView[] = ["all"];
/** Rows shown at first, and more at each request, as in the alarm queue. */
const PAGE = 50;
const READ = 500; // cases read at a time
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
  const connector = params.get("connector_id") ?? "";
  const sort = params.get("sort") ?? DEFAULT_SORT;
  const q = params.get("q") ?? "";
  const selection = useSelection();
  const canBulk = can("alarm.handle");
  const [shown, setShown] = useState(PAGE);
  const [search, setSearch] = useState(q);
  const update = (patch: Record<string, string | string[] | null>) => {
    setShown(PAGE);
    selection.clear();  // a selection belongs to the list it was made on
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v == null || v === "" || (Array.isArray(v) && v.length === 0)) next.delete(k);
      else next.set(k, Array.isArray(v) ? v.join(",") : v);
    }
    setParams(next, { replace: true });
  };
  const organizations = useQuery({ queryKey: ["organizations"], enabled: can("organization.read"),
    queryFn: () => api.get<Organization[]>("/api/v1/organizations") });
  const order = { sort, onSort: (v: string) => update({ sort: v === DEFAULT_SORT ? null : v }) };
  const pools = useOrgPools(poolId, () => update({ pool: null }));
  const withAi = can("ai.use");
  const connectors = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"), enabled: can("connector.read") });
  const query = new URLSearchParams({ view });
  if (organization) query.set("organization_id", organization);
  pools.organizationIds.forEach((id) => query.append("organization_id", id));
  if (connector) query.set("connector_id", connector);
  if (q) query.set("q", q);
  /** The request's query: the time range turned into from/to now. */
  const at = (extra: [string, string][] = []) => {
    const out = new URLSearchParams(query);
    extra.forEach(([k, v]) => out.append(k, v));
    const b = bounds(time);
    if (b.from) out.set("from", b.from);
    if (b.to) out.set("to", b.to);
    return out.toString();
  };
  const read = Math.ceil(shown / READ) * READ;
  const listed = [query.toString(), severity.join(","), sort, time];
  const list = useQuery({ queryKey: ["cases", ...listed, read], enabled: pools.ready, refetchInterval: REFRESH_MS,
    // More of the same list: its rows stay while the next ones are read.
    placeholderData: (previous: CaseItem[] | undefined, q) => (listed.every((v, i) => q?.queryKey[i + 1] === v) ? previous : undefined),
    queryFn: () => api.get<CaseItem[]>(`/api/v1/cases?${at([["sort", sort], ["limit", String(read)], ...severity.map((x): [string, string] => ["severity", x])])}`) });
  // Counts for the severity menu: every filter but severity.
  const sevCounts = useQuery({ queryKey: ["cases", "severity-counts", query.toString(), time], enabled: pools.ready, refetchInterval: REFRESH_MS,
    queryFn: () => api.get<Record<Severity, number>>(`/api/v1/cases/severity-counts?${at()}`) });
  const orgIds = organization ? [organization] : pools.organizationIds;
  // Counts for the view menu: every filter but the view.
  const counts = useQuery({ queryKey: ["case-counts", "views", query.toString(), severity.join(","), time], enabled: pools.ready, refetchInterval: REFRESH_MS,
    queryFn: () => api.get<Record<string, number>>(`/api/v1/cases/counts?${at(severity.map((x): [string, string] => ["severity", x]))}`) });
  // Without any filter: what the filtered rows are out of.
  const totals = useQuery({ queryKey: ["case-counts"], queryFn: () => api.get<Record<string, number>>("/api/v1/cases/counts"), refetchInterval: REFRESH_MS });
  const filtered = severity.length > 0 || !!organization || !!poolId || !!connector || !!q || !!time;
  const found = list.data ?? [];
  // All the cases of the view: a list that was not read whole says how many it is of.
  const total = found.length < read && !list.isPlaceholderData ? found.length : Math.max(found.length, counts.data?.[view] ?? 0);
  const rows = found.slice(0, shown);
  const picked = found.filter((c) => selection.selected.has(c.id));
  // The one organization of the selected cases: who can be assigned.
  const orgsPicked = new Set(picked.map((c) => c.organization_id));
  const groups: [string, CaseView[]][] = [...(withAi ? [["decide", DECIDE] as [string, CaseView[]]] : []), ["work", WORK], ["rest", REST]];
  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("cases.title")}>
        <ListUpdated at={list.dataUpdatedAt} />
        {canBulk && <Link className="btn primary" to="/cases/new"><Icon name="plus" /> {t("cases.wizard.title")}</Link>}
      </PageHead>
      <CasesTrend organizationIds={orgIds} ready={pools.ready} refreshMs={REFRESH_MS} />
      <section className="panel" style={{ overflow: "visible" }}>
        <div className="toolbar has-search" style={{ flexWrap: "wrap", rowGap: 8 }}>
          <SelectFilter<CaseView> label={t("alarms.view")} strong value={view} onChange={(v) => update({ view: v === "open" ? null : v })}
            options={groups.flatMap(([g, views]) => views.map((v) => ({ value: v, label: t(v === "to_verify" ? "cases.view_to_verify" : `alarms.view_${v}`),
              count: counts.data?.[v], group: g === "rest" ? "" : t(`alarms.view_group_${g}`) })))} />
          <span className="divider" aria-hidden="true" />
          <MultiFilter<Severity> label={t("alarm.severity")} values={severity} onChange={(v) => update({ severity: v })}
            allLabel={t("alarms.all_severities")} onlyLabel={t("alarms.only_this")}
            options={SEVERITIES.map((sv) => ({ value: sv, label: <SeverityLabel severity={sv} />, short: t(`severity.${sv}`), count: sevCounts.data?.[sv] }))} />
          <OrganizationFilter organizations={organizations.data ?? []} pools={pools.pools} orgId={organization} poolId={poolId}
            onAll={() => update({ organization_id: null, pool: null })}
            onOrg={(id) => update({ organization_id: id, pool: null })}
            onPool={(id) => update({ pool: id, organization_id: null })}
            onNewPool={() => setPoolEdit("new")} onEditPool={(pp) => setPoolEdit(pp)} />
          {connectors.data && (
            <SelectFilter label={t("alarm.source")} value={connector} active={!!connector} onChange={(v) => update({ connector_id: v })}
              options={[{ value: "", label: t("alarms.all_sources"), short: t("alarms.all_f") }, ...connectors.data.map((c) => ({ value: c.id, label: c.name }))]} />
          )}
        </div>
        <div className="toolbar-search">
          <form onSubmit={(e) => { e.preventDefault(); update({ q: search.trim() || null }); }}>
            <input className="input" type="search" value={search} onChange={(e) => { setSearch(e.target.value); if (!e.target.value && q) update({ q: null }); /* emptied, with its cross too */ }}
              placeholder={t("cases.search")} aria-label={t("cases.search")} />
          </form>
          <TimeRangePicker value={time} onChange={(v) => update({ time: v || null })} />
        </div>
        {filtered && (
          <FiltersApplied text={t("cases.filtered", { shown: total, total: totals.data?.[view] ?? total })}
            onClear={() => { setSearch(""); update({ severity: [], organization_id: null, pool: null, connector_id: null, q: null, time: null }); }} />
        )}
        <ErrorAlert error={list.error ?? pools.error} />
        {canBulk && <BulkActions kind="cases" selected={[...selection.selected]} onClear={selection.clear}
          organizationId={picked.length === selection.selected.size && orgsPicked.size === 1 ? [...orgsPicked][0] : null}
          toVerify={picked.reduce((n, c) => n + c.to_verify, 0)} />}
        <div className="table-wrap">
          <table className="tbl queue cases">
            <colgroup>{canBulk && <col className="c-select" />}<col className="c-sev" /><col className="c-id" /><col /><col className="c-composition" />{withAi && <col className="c-ai" />}
              <col className="c-state" /><col className="c-owner" /><col className="c-age" /></colgroup>
            <thead><tr>
              {canBulk && <SelectAll ids={rows.map((c) => c.id)} selection={selection} label={t("cases.select_all")} />}
              <SortHeader column="severity" {...order}>{t("alarm.severity")}</SortHeader><SortHeader column="id" {...order}>{t("alarms.col_id")}</SortHeader><SortHeader column="title" {...order}>{t("cases.col_case")}</SortHeader>
              <SortHeader column="composition" {...order}>{t("cases.col_composition")}</SortHeader>
              {withAi && <SortHeader column="verdict" {...order}>{t("alarms.col_ai_verdict")}</SortHeader>}<SortHeader column="state" {...order}>{t("alarm.state")}</SortHeader><SortHeader column="owner" {...order}>{t("alarm.owner")}</SortHeader>
              <SortHeader column="age" {...order}>{t("alarm.age")}</SortHeader>
            </tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className={`clickable sev-row ${c.severity}`} onClick={() => navigate(`/cases/${c.id}`)}>
                  {canBulk && <SelectRow id={c.id} selection={selection} label={t("alarms.select_alarm", { ref: c.ref })} />}
                  <td className="sev-cell"><SeverityLabel severity={c.severity} /></td>
                  <td className="mono">{c.ref}</td>
                  <td className="alarm-cell">
                    <a className="alarm-title" href={`/cases/${c.id}`} onClick={titleClick}>{caseName(c.subjects)}</a>
                    <div className="alarm-sub">
                      {c.organization}<span className="sep">·</span>
                      {c.duplicate_count ? `${t("cases.alarms_n", { count: c.alarm_count })}, ${t("cases.duplicates_n", { count: c.duplicate_count })}`
                        : t("cases.alarms_n", { count: c.alarm_count })}
                      {c.tactics.length > 0 && <><span className="sep">·</span>{c.tactics.map(tacticLabel).join(" → ")}</>}
                    </div>
                  </td>
                  <td>{c.to_verify > 0 ? t("cases.composition_to_verify", { count: c.to_verify, total: c.alarm_count })
                    : t(`cases.status_${c.status}`)}</td>
                  {withAi && <AiVerdictCell inv={c.lead?.investigation ?? null} />}
                  <td title={c.lead ? t(`state.${c.lead.state}`) : undefined}>{c.lead ? <StateTag state={c.lead.state} /> : "—"}</td>
                  <td className={c.lead?.owner ? "" : "unassigned"} title={c.lead?.owner?.name}>{c.lead?.owner?.name ?? t("alarm.unassigned")}</td>
                  <td className="mono muted" title={formatDateTime(c.created_at)}>{formatRelative(c.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!list.isPending && rows.length === 0 && <div className="empty">{t(view === "all" ? "cases.empty_all" : "cases.empty")}</div>}
        </div>
        <ListFooter shown={rows.length} total={total} onMore={total > shown ? () => setShown((n) => n + PAGE) : undefined} />
      </section>
      <PoolManager edit={poolEdit} activeId={poolId} organizations={organizations.data ?? []} onClose={() => setPoolEdit(null)}
        onSelect={(id) => update({ pool: id, organization_id: null })} />
    </>
  );
}
