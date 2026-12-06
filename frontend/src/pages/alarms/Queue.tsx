import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AlarmPage, AlarmView, Connector, Customer, Severity } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { SEVERITIES, SeverityLabel, StateTag } from "../../components/AlarmBits";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";

const VIEWS: AlarmView[] = ["open", "unassigned", "mine", "waiting_customer", "closed_recent"];
// Until real-time updates arrive (0.3), the queue refreshes on its own.
const REFRESH_MS = 30_000;

export function AlarmQueue() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const view = (params.get("view") as AlarmView) || "open";
  const severity = params.getAll("severity") as Severity[];
  const customer = params.get("customer_id") ?? "";
  const connector = params.get("connector_id") ?? "";
  const sort = params.get("sort") ?? "priority";
  const q = params.get("q") ?? "";
  const [search, setSearch] = useState(q);

  const update = (changes: Record<string, string | string[] | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      next.delete(k);
      if (Array.isArray(v)) v.forEach((x) => next.append(k, x));
      else if (v) next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  const query = new URLSearchParams({ view, sort, limit: "50" });
  severity.forEach((s) => query.append("severity", s));
  if (customer) query.set("customer_id", customer);
  if (connector) query.set("connector_id", connector);
  if (q) query.set("q", q);

  const counts = useQuery({ queryKey: ["alarm-counts"], queryFn: () => api.get<Record<string, number>>("/api/v1/alarms/counts"), refetchInterval: REFRESH_MS });
  const customers = useQuery({ queryKey: ["customers"], queryFn: () => api.get<Customer[]>("/api/v1/customers") });
  const connectors = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"), enabled: can("connector.read") });
  const list = useInfiniteQuery({
    queryKey: ["alarms", query.toString()],
    queryFn: ({ pageParam }) => api.get<AlarmPage>(`/api/v1/alarms?${query.toString()}${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ""}`),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: REFRESH_MS,
  });
  const rows = list.data?.pages.flatMap((p) => p.items) ?? [];
  const total = list.data?.pages[0]?.total ?? 0;

  const take = useMutation({
    mutationFn: (id: string) => api.post(`/api/v1/alarms/${id}/take`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["alarms"] });
      void qc.invalidateQueries({ queryKey: ["alarm-counts"] });
      toast.success(t("alarm.taken"));
    },
    onError: (e) => toast.error(e),
  });

  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("alarms.title")}>
        <span className="muted" style={{ fontSize: 12 }}>
          {t("alarms.updated", { time: list.dataUpdatedAt ? formatDateTime(new Date(list.dataUpdatedAt).toISOString()) : "—" })}
        </span>
        <button className="btn" type="button" onClick={() => void list.refetch()}>{t("common.refresh")}</button>
      </PageHead>

      <div className="tabs" role="tablist" aria-label={t("alarms.views")}>
        {VIEWS.map((v) => (
          <button key={v} role="tab" type="button" aria-selected={view === v} onClick={() => update({ view: v })}>
            {t(`alarms.view_${v}`)}<span className="count">{counts.data?.[v] ?? ""}</span>
          </button>
        ))}
      </div>

      <section className="panel" style={{ overflow: "hidden" }}>
        <div className="toolbar">
          <form onSubmit={(e) => { e.preventDefault(); update({ q: search.trim() || null }); }} style={{ flex: "0 1 320px", display: "flex" }}>
            <input className="input" type="search" value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder={t("alarms.search")} aria-label={t("alarms.search")} />
          </form>
          <div role="group" aria-label={t("alarm.severity")} style={{ display: "flex", gap: 6 }}>
            {SEVERITIES.map((s) => (
              <button key={s} type="button" className="chip" aria-pressed={severity.includes(s)}
                onClick={() => update({ severity: severity.includes(s) ? severity.filter((x) => x !== s) : [...severity, s] })}>
                <span className={`sq ${s}`} aria-hidden="true" />{t(`severity.${s}`)}
              </button>
            ))}
          </div>
          <select className="input" style={{ width: 200 }} aria-label={t("alarm.customer")} value={customer} onChange={(e) => update({ customer_id: e.target.value })}>
            <option value="">{t("alarms.all_customers")}</option>
            {customers.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          {connectors.data && (
            <select className="input" style={{ width: 180 }} aria-label={t("alarm.source")} value={connector} onChange={(e) => update({ connector_id: e.target.value })}>
              <option value="">{t("alarms.all_sources")}</option>
              {connectors.data.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          )}
          <label className="muted" style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 8, fontSize: 12 }}>
            {t("alarms.sort")}
            <select className="input" style={{ width: 160 }} value={sort} onChange={(e) => update({ sort: e.target.value })}>
              <option value="priority">{t("alarms.sort_priority")}</option>
              <option value="newest">{t("alarms.sort_newest")}</option>
            </select>
          </label>
        </div>
        <ErrorAlert error={list.error} />
        <div className="table-wrap">
          <table className="tbl" style={{ minWidth: 980 }}>
            <thead>
              <tr>
                <th>{t("alarm.severity")}</th>
                <th>{t("alarm.reference")}</th>
                <th>{t("alarm.title")}</th>
                <th>{t("alarm.customer")}</th>
                <th>{t("alarm.source")}</th>
                <th>{t("alarm.state")}</th>
                <th>{t("alarm.owner")}</th>
                <th style={{ textAlign: "right" }}>{t("alarm.age")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id} className="clickable" onClick={() => navigate(`/alarms/${a.id}`)}>
                  <td><SeverityLabel severity={a.severity} /></td>
                  <td className="mono muted">{a.external_ref ?? "—"}</td>
                  <td className="title-cell"><a href={`/alarms/${a.id}`} onClick={(e) => e.preventDefault()}>{a.title}</a></td>
                  <td>{a.customer.name}</td>
                  <td className="muted">{a.connector.name}</td>
                  <td><StateTag state={a.state} /></td>
                  <td className={a.owner ? "" : "unassigned"}>{a.owner?.name ?? t("alarm.unassigned")}</td>
                  {/* Age of the detection in its source; the import time is in the tooltip. */}
                  <td className="mono muted" style={{ textAlign: "right" }}
                    title={`${t("alarm.created_at_source")}: ${formatDateTime(a.source_created_at)} · ${t("alarm.imported_at")}: ${formatDateTime(a.created_at)}`}>
                    {formatRelative(a.source_created_at ?? a.created_at)}</td>
                  <td className="actions">
                    {!a.owner && a.state !== "closed" && can("alarm.handle") && (
                      <button className="btn small" type="button" disabled={take.isPending}
                        onClick={(e) => { e.stopPropagation(); take.mutate(a.id); }}>{t("alarm.take")}</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!list.isLoading && rows.length === 0 && <div className="empty">{t("alarms.empty")}</div>}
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
    </>
  );
}
