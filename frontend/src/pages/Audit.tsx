import { useInfiniteQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { AuditRecord } from "../api/types";
import { ErrorAlert } from "../components/Feedback";
import { RowToggle } from "../components/RowToggle";
import { Icon } from "../components/Icon";
import { formatDateTime } from "../i18n";
import { PageHead } from "../layouts/Shell";

interface Filters {
  action: string;
  actor: string;
  target: string;
  outcome: string;
}

function params(f: Filters, extra: Record<string, string> = {}): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries({ ...f, ...extra })) if (v) p.set(k, v);
  return p.toString();
}

export function Audit() {
  const { t, i18n } = useTranslation();
  const [draft, setDraft] = useState<Filters>({ action: "", actor: "", target: "", outcome: "" });
  const [filters, setFilters] = useState(draft);
  const [open, setOpen] = useState<number | null>(null);

  const q = useInfiniteQuery({
    queryKey: ["audit", filters],
    queryFn: ({ pageParam }) =>
      api.get<{ items: AuditRecord[]; next_before_id: number | null }>(
        `/api/v1/audit?${params(filters, pageParam ? { before_id: String(pageParam) } : {})}`),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_before_id ?? undefined,
  });
  const rows = q.data?.pages.flatMap((p) => p.items) ?? [];
  // Colour only where someone must look: denied and failed. Success is the normal case.
  const outcomeClass = { succeeded: "", denied: "danger", failed: "warn" } as const;

  return (
    <>
      <PageHead crumb={t("nav.governance")} title={t("audit.title")}>
        <a className="btn" href={`/api/v1/audit/export.csv?${params(filters)}`} download>
          <Icon name="download" /> {t("audit.export")}
        </a>
      </PageHead>
      <section className="panel">
        <form className="toolbar" onSubmit={(e) => { e.preventDefault(); setFilters(draft); }}>
          <select className="input" style={{ maxWidth: 260 }} aria-label={t("audit.action")} value={draft.action} onChange={(e) => setDraft({ ...draft, action: e.target.value })}>
            <option value="">{t("audit.any_action")}</option>
            {Object.keys(i18n.getResourceBundle(i18n.language, "translation")?.audit_actions ?? {}).sort()
              .map((a) => ({ a, label: t(`audit_actions.${a}`) })).sort((x, y) => x.label.localeCompare(y.label))
              .map(({ a, label }) => <option key={a} value={a}>{label}</option>)}
          </select>
          <input className="input" style={{ maxWidth: 200 }} placeholder={t("audit.actor")} aria-label={t("audit.actor")} value={draft.actor} onChange={(e) => setDraft({ ...draft, actor: e.target.value })} />
          <input className="input" style={{ maxWidth: 200 }} placeholder={t("audit.target")} aria-label={t("audit.target")} value={draft.target} onChange={(e) => setDraft({ ...draft, target: e.target.value })} />
          <select className="input" style={{ maxWidth: 160 }} aria-label={t("audit.outcome")} value={draft.outcome} onChange={(e) => setDraft({ ...draft, outcome: e.target.value })}>
            <option value="">{t("audit.any_outcome")}</option>
            <option value="succeeded">{t("audit.outcome_succeeded")}</option>
            <option value="denied">{t("audit.outcome_denied")}</option>
            <option value="failed">{t("audit.outcome_failed")}</option>
          </select>
          <button className="btn" type="submit">{t("common.apply")}</button>
        </form>
        <ErrorAlert error={q.error} />
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>{t("audit.time")}</th><th>{t("audit.actor")}</th><th>{t("audit.action")}</th>
                <th style={{ minWidth: 200 }}>{t("audit.target")}</th><th>{t("audit.outcome")}</th><th>{t("audit.ip")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <Fragment key={r.id}>
                  <tr onClick={() => setOpen(open === r.id ? null : r.id)} style={{ cursor: "pointer" }}>
                    <td className="mono muted">{formatDateTime(r.ts)}</td>
                    <td>{r.actor_type === "system" || !r.actor_label ? t(`audit.actor_${r.actor_type}`) : r.actor_label}</td>
                    <td className="nowrap" title={r.action}><RowToggle open={open === r.id}>{t(`audit_actions.${r.action}`, { defaultValue: r.action })}</RowToggle></td>
                    <td style={{ overflowWrap: "anywhere" }}>{r.target_label ?? r.target_id ?? "—"}</td>
                    <td><span className={`tag ${outcomeClass[r.outcome]}`}>{t(`audit.outcome_${r.outcome}`)}</span></td>
                    <td className="mono muted">{r.actor_ip ?? "—"}</td>
                  </tr>
                  {open === r.id && (
                    <tr>
                      <td colSpan={6} style={{ background: "var(--panel-head)" }}>
                        <dl className="props">
                          <dt>{t("audit.record")}</dt><dd className="mono">#{r.id}</dd>
                          <dt>{t("audit.request_id")}</dt><dd className="mono">{r.request_id ?? "—"}</dd>
                          <dt>{t("audit.changes")}</dt>
                          <dd><pre className="mono" style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: 12 }}>{r.changes ? JSON.stringify(r.changes, null, 2) : "—"}</pre></dd>
                        </dl>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
          {!q.isLoading && rows.length === 0 && <div className="empty">{t("audit.empty")}</div>}
        </div>
        {q.hasNextPage && (
          <div style={{ padding: 12, textAlign: "center" }}>
            <button className="btn" type="button" onClick={() => void q.fetchNextPage()} disabled={q.isFetchingNextPage}>{t("common.load_more")}</button>
          </div>
        )}
      </section>
    </>
  );
}
