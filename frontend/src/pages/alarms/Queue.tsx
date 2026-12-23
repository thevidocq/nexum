import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AlarmPage, AlarmView, Connector, Organization, Severity } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { SEVERITIES, SeverityLabel, StateTag } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { MultiFilter, SelectFilter } from "../../components/FilterMenu";
import { OrganizationFilter } from "../../components/OrganizationFilter";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AiVerdictCell } from "./AiVerdictCell";
import { BulkActions } from "./BulkActions";
import { PoolManager } from "../../components/PoolManager";
import { organizationQuery, useOrgPools, type OrgPool } from "../../components/pools";
import { useRememberList } from "../../components/listAddress";
import { SeriesMark } from "./SeriesMark";
import { QueueTrend } from "./QueueTrend";
import { TimeRangePicker } from "../../components/TimeRangePicker";
import { bounds } from "../../components/timeRange";
import { useSaveAlarmQueueState } from "./queueState";

// The views, in groups: what waits for a decision (by the latest investigation; with AI use only), the work by state
// and owner, then the closed and everything.
const DECIDE: AlarmView[] = ["awaiting", "needs_analyst", "running"];
const WORK: AlarmView[] = ["open", "unassigned", "mine", "stalled", "waiting_organization", "escalated"];
const REST: AlarmView[] = ["closed_recent", "all"];
// Until real-time updates arrive (0.3), the queue refreshes on its own.
const REFRESH_MS = 30_000;

export function AlarmQueue() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const view = (params.get("view") as AlarmView) || "open";
  const groups: [string, AlarmView[]][] = [
    ...(can("ai.use") ? [["decide", DECIDE] as [string, AlarmView[]]] : []), ["work", WORK], ["rest", REST]];
  const severity = params.getAll("severity") as Severity[];
  const organization = params.get("organization_id") ?? "";
  const poolId = params.get("pool") ?? "";
  const connector = params.get("connector_id") ?? "";
  const sort = params.get("sort") ?? "priority";
  const q = params.get("q") ?? "";
  const time = params.get("time") ?? "";
  // From an alarm's footer: the alarms related to it (same organization, an entity in common, last 30 days).
  const relatedTo = params.get("related_to") ?? "";
  const relatedRef = params.get("related_ref") ?? "";
  // Where the user leaves the queue is where sign-in takes them back (not a related-alarms list).
  useSaveAlarmQueueState({ view, sort: sort === "newest" ? "newest" : "priority", severity,
    organization_id: organization || null, connector_id: connector || null, pool: poolId || null,
    time: time && !time.startsWith("abs:") ? time : null }, !relatedTo);
  useRememberList("/alarms", !relatedTo);
  const [search, setSearch] = useState(q);
  // The alarms selected for a bulk investigation (ids), kept while the list refreshes.
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [poolEdit, setPoolEdit] = useState<OrgPool | "new" | null>(null);
  const canInvestigate = can("ai.use");
  const canBulk = can("alarm.handle");
  const toggle = (id: string) => setSelected((x) => { const n = new Set(x); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  const update = (changes: Record<string, string | string[] | null>) => {
    setSelected(new Set());  // a selection belongs to the list it was made on
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      next.delete(k);
      if (Array.isArray(v)) v.forEach((x) => next.append(k, x));
      else if (v) next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  const pools = useOrgPools(poolId, () => update({ pool: null }));
  const query = new URLSearchParams({ view, sort, limit: "50" });
  // A pool is sent as its organizations: they are in the cache key too, so an edited pool reloads the queue.
  pools.organizationIds.forEach((id) => query.append("organization_id", id));
  severity.forEach((s) => query.append("severity", s));
  if (organization) query.set("organization_id", organization);
  if (connector) query.set("connector_id", connector);
  if (q) query.set("q", q);
  if (relatedTo) query.set("related_to", relatedTo);
  if (time) query.set("time", time); // the range as chosen: in the cache key; the bounds are computed at each fetch
  /** The request's query: the range turned into from/to now, so "last 24 hours" slides with every refresh. */
  const at = (qs: URLSearchParams) => {
    const out = new URLSearchParams(qs);
    out.delete("time");
    const b = bounds(time);
    if (b.from) out.set("from", b.from);
    if (b.to) out.set("to", b.to);
    return out.toString();
  };

  const counts = useQuery({ queryKey: ["alarm-counts"], queryFn: () => api.get<Record<string, number>>("/api/v1/alarms/counts"), refetchInterval: REFRESH_MS });
  // The view and band counters follow the organization filter; `counts` (shared with the menu badge) stays the total.
  const orgIds = organization ? [organization] : pools.organizationIds;
  const viewCounts = useQuery({ queryKey: ["alarm-counts", orgIds], enabled: pools.ready, refetchInterval: REFRESH_MS,
    queryFn: () => api.get<Record<string, number>>(`/api/v1/alarms/counts${organizationQuery(orgIds)}`) });
  const organizations = useQuery({ queryKey: ["organizations"], queryFn: () => api.get<Organization[]>("/api/v1/organizations") });
  const connectors = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"), enabled: can("connector.read") });
  const list = useInfiniteQuery({
    queryKey: ["alarms", query.toString()],
    enabled: pools.ready,
    queryFn: ({ pageParam }) => api.get<AlarmPage>(`/api/v1/alarms?${at(query)}${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ""}`),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: REFRESH_MS,
  });
  // Counts for the severity menu: every filter but severity.
  const sevQuery = new URLSearchParams(query);
  sevQuery.delete("severity"); sevQuery.delete("sort"); sevQuery.delete("limit");
  const sevCounts = useQuery({ queryKey: ["alarm-severity-counts", sevQuery.toString()], enabled: pools.ready,
    queryFn: () => api.get<Record<Severity, number>>(`/api/v1/alarms/severity-counts?${at(sevQuery)}`), refetchInterval: REFRESH_MS });
  const filtered = severity.length > 0 || !!organization || !!poolId || !!connector || !!q || !!relatedTo || !!time;
  const rows = list.data?.pages.flatMap((p) => p.items) ?? [];
  // The one organization of the selected alarms (null: several, or an alarm no longer listed): who can be assigned.
  const selectedOrgs = new Set([...selected].map((id) => rows.find((a) => a.id === id)?.organization.id ?? null));
  const selectedOrg = selectedOrgs.size === 1 ? [...selectedOrgs][0]! : null;
  const total = list.data?.pages[0]?.total ?? 0;


  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("alarms.title")}>
        <span className="muted" style={{ fontSize: 12 }}>
          {t("alarms.updated", { time: list.dataUpdatedAt ? formatDateTime(new Date(list.dataUpdatedAt).toISOString()) : "—" })}
        </span>
      </PageHead>

      <QueueTrend unassigned={viewCounts.data?.unassigned} organizationIds={orgIds} ready={pools.ready} refreshMs={REFRESH_MS} />

      <section className="panel" style={{ overflow: "visible" }}>
        <div className="toolbar has-search" style={{ flexWrap: "wrap", rowGap: 8 }}>
          <SelectFilter<AlarmView> label={t("alarms.view")} strong value={view} onChange={(v) => update({ view: v })}
            options={groups.flatMap(([g, views]) => views.map((v) => ({ value: v, label: t(`alarms.view_${v}`), count: viewCounts.data?.[v],
              group: g === "rest" ? "" : t(`alarms.view_group_${g}`) })))} />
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
          <div className="toolbar-right">
            <SelectFilter label={t("alarms.sort")} value={sort} align="right" onChange={(v) => update({ sort: v })}
              options={[{ value: "priority", label: t("alarms.sort_priority") }, { value: "newest", label: t("alarms.sort_newest") }]} />
          </div>
        </div>
        {/* The search on its own row, as wide as the queue: titles, references and entities are long. */}
        <div className="toolbar-search">
          <form onSubmit={(e) => { e.preventDefault(); update({ q: search.trim() || null }); }}>
            <input className="input" type="search" value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder={t("alarms.search")} aria-label={t("alarms.search")} />
          </form>
          <TimeRangePicker value={time} onChange={(v) => update({ time: v || null })} />
        </div>
        {filtered && (
          <div className="filters-applied">
            <span>{relatedTo ? t("alarms.related_to", { ref: relatedRef || "—", count: total })
              : t("alarms.filtered", { shown: total, total: counts.data?.[view] ?? total })}</span>
            <button type="button" onClick={() => { setSearch(""); update({ severity: [], organization_id: null, pool: null, connector_id: null, q: null, related_to: null, related_ref: null, time: null }); }}>
              {t("alarms.clear_filters")}</button>
          </div>
        )}
        <ErrorAlert error={list.error ?? pools.error} />
        {can("alarm.handle") && (
          <BulkActions selected={[...selected]} organizationId={selectedOrg}
            onDone={() => setSelected(new Set())} onClear={() => setSelected(new Set())} />
        )}
        <div className="table-wrap">
          {/* One alarm per row: selection, severity, the alarm's id in its source, the title with its origin under it, its case, the AI verdict, then who and how old. */}
          <table className="tbl queue">
            <colgroup>{canBulk && <col className="c-select" />}<col className="c-sev" /><col className="c-id" /><col /><col className="c-case" />
              {canInvestigate && <col className="c-ai" />}<col className="c-state" /><col className="c-owner" /><col className="c-age" /></colgroup>
            <thead>
              <tr>
                {canBulk && (
                  <th className="select-cell"><input type="checkbox" aria-label={t("alarms.select_all")}
                    checked={rows.length > 0 && rows.every((a) => selected.has(a.id))}
                    onChange={(e) => setSelected(e.target.checked ? new Set(rows.map((a) => a.id)) : new Set())} /></th>
                )}
                <th>{t("alarm.severity")}</th>
                <th>{t("alarms.col_id")}</th>
                <th>{t("alarms.col_alarm")}</th>
                <th>{t("investigation.kv_case")}</th>
                {canInvestigate && <th>{t("alarms.col_ai_verdict")}</th>}
                <th>{t("alarm.state")}</th>
                <th>{t("alarm.owner")}</th>
                <th style={{ textAlign: "right" }}>{t("alarm.age")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id} className={`clickable sev-row ${a.severity}`} onClick={() => navigate(`/alarms/${a.id}`)}>
                  {canBulk && (
                    <td className="select-cell" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label={t("alarms.select_alarm", { ref: a.external_ref ?? a.title })}
                        checked={selected.has(a.id)} onChange={() => toggle(a.id)} /></td>
                  )}
                  <td><SeverityLabel severity={a.severity} /></td>
                  <td className="mono">{a.external_ref ?? "—"}</td>
                  <td className="alarm-cell">
                    <a className="alarm-title" href={`/alarms/${a.id}`} onClick={(e) => e.preventDefault()}>{a.title}</a>
                    <div className="alarm-sub">
                      {a.organization.name}<span className="sep">·</span>{a.connector.name}
                      <SeriesMark alarm={a} />
                    </div>
                  </td>
                  <td>{a.case ? <Link className="mono mark-link" to={`/cases/${a.case.id}`} onClick={(e) => e.stopPropagation()}>{a.case.ref}</Link>
                    : <span className="muted">—</span>}</td>
                  {canInvestigate && <AiVerdictCell inv={a.investigation} />}
                  <td title={t(`state.${a.state}`)}><StateTag state={a.state} /></td>
                  <td className={a.owner ? "" : "unassigned"} title={a.owner?.name}>
                    {a.owner?.name ?? t("alarm.unassigned")}
                    {/* Owned but untouched for too long: a quiet marker, surfaced in the Stalled view. */}
                    {a.stalled_hours != null && <div className="stalled-mark">{t("alarms.stalled_for", { count: a.stalled_hours })}</div>}
                  </td>
                  {/* Age of the detection in its source; the import time is in the tooltip. */}
                  <td className="mono muted" style={{ textAlign: "right" }}
                    title={`${t("alarm.created_at_source")}: ${formatDateTime(a.source_created_at)} · ${t("alarm.imported_at")}: ${formatDateTime(a.created_at)}`}>
                    {formatRelative(a.source_created_at ?? a.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!list.isPending && rows.length === 0 && <div className="empty">{t("alarms.empty")}</div>}
        </div>
        <div className="toolbar" style={{ borderBottom: 0, borderTop: "1px solid var(--border)" }}>
          <span className="muted" style={{ fontSize: 12 }}>{t("alarms.shown", { shown: rows.length, total })}</span>
          {list.hasNextPage && (
            <button className="btn small" type="button" style={{ marginLeft: "auto" }} onClick={() => void list.fetchNextPage()} disabled={list.isFetchingNextPage}>
              {t("common.load_more")}
            </button>
          )}
        </div>
      </section>
      <PoolManager edit={poolEdit} activeId={poolId} organizations={organizations.data ?? []} onClose={() => setPoolEdit(null)}
        onSelect={(id) => update({ pool: id, organization_id: null })} />
    </>
  );
}
