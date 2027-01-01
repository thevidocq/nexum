import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { Connector, ServiceState, TenantStatus } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert } from "../../components/Feedback";
import { SourcesTable, sourceCounts } from "../../components/SourcesTable";
import { formatNumber, formatRelative, formatDateTime } from "../../i18n";
import { PageHead } from "../../layouts/Shell";

const DOT: Record<string, string> = {
  ok: "healthy", idle: "unknown", off: "unknown", errors: "degraded", degraded: "degraded", failing: "failing",
  unconfigured: "failing", unreachable: "failing",
};

/** System status of the tenant: the whole Nexum stack as it serves the tenant (platform services, sources, AI
 *  services, integrations, processing). Read only for analysts; administrators open a source from its row. */
export function SystemStatus() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"), refetchInterval: 30_000 });
  const st = useQuery({ queryKey: ["tenant-status"], queryFn: () => api.get<TenantStatus>("/api/v1/status"), refetchInterval: 30_000 });
  const all = q.data ?? [];
  const n = sourceCounts(all);
  const d = st.data;
  const state = (s: string) => (
    <span className="sev"><span className={`dot ${DOT[s] ?? "unknown"}`} aria-hidden="true" />{t(`status.s_${s}`)}</span>
  );
  // "x / y" of what is in use (a service not in use counts neither way); "—" when nothing is.
  const ratio = (xs: { status: ServiceState }[]): [string, string | undefined] => {
    const used = xs.filter((x) => x.status !== "off");
    const ok = used.filter((x) => x.status === "ok" || x.status === "idle").length;
    return used.length ? [`${ok} / ${used.length}`, ok < used.length ? "var(--danger-text)" : undefined] : ["—", undefined];
  };
  const waitingOut = d?.pipeline.filter((p) => p.name === "source_updates" || p.name === "playbooks")
    .reduce((a, p) => a + p.failed_24h, 0) ?? 0;
  const tiles: [string, ReactNode, string?][] = d ? [
    [t("status.overall"), <span className="stat-state">{state(d.overall)}</span>],
    [t("status.tile_sources"), `${n.healthy} / ${n.total}`, n.failing ? "var(--danger-text)" : n.degraded ? "var(--warn)" : undefined],
    [t("status.tile_ai"), ...ratio(d.ai)],
    [t("status.tile_integrations"), ...ratio(d.integrations)],
    [t("status.tile_queue"), d.pipeline.find((p) => p.name === "analyses")?.waiting ?? 0],
    [t("status.tile_outbound_failed"), waitingOut, waitingOut ? "var(--danger-text)" : undefined],
  ] : [];

  return (
    <>
      <PageHead crumb={t("nav.governance")} title={t("status.title")} />
      <div className="meta-line" style={{ marginTop: -6 }}>
        {d && <span>{t("status.updated_at", { time: formatDateTime(d.generated_at) })}</span>}
        <span>{t("status.refresh")}</span>
      </div>
      <ErrorAlert error={st.error ?? q.error} />
      {d && (
        <div className="summary-wrap"><section className="summary-grid" aria-label={t("status.summary")}>
          {tiles.map(([label, v, color]) => (
            <div key={label} className="panel stat"><div className="muted" style={{ fontSize: 12 }}>{label}</div>
              <div className="v" style={{ color }}>{v}</div></div>
          ))}
        </section></div>
      )}

      {d && (
        <section className="panel">
          <div className="panel-head">{t("status.platform")}</div>
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th style={{ width: "28%" }}>{t("status.component")}</th><th style={{ width: "20%" }}>{t("status.state")}</th><th>{t("status.detail")}</th></tr></thead>
              <tbody>
                {d.platform.map((c) => (
                  <tr key={c.name}>
                    <td style={{ fontWeight: 500 }}>{t(`status.c_${c.name}`)}</td>
                    <td>{state(c.status === "failing" ? "unreachable" : c.status)}</td>
                    <td className="mono muted">{componentDetail(t, c)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="panel">
        <div className="panel-head">{t("status.sources")}</div>
        <SourcesTable sources={all} groupByOrganization
          onOpen={can("connector.manage") ? (c) => navigate(`/organizations/${c.organization.id}/sources/${c.id}`) : undefined} />
      </section>

      {d && (
        <section className="panel">
          <div className="panel-head">{t("status.ai_services")}
            <span className="ph-right set-status">{t("status.tokens_used", {
              today: formatNumber(d.tokens.today), limit: d.tokens.limit ? formatNumber(d.tokens.limit) : "—" })}</span></div>
          <div className="table-wrap">
            <table className="tbl" style={{ minWidth: 980 }}>
              <thead><tr>
                <th>{t("status.service")}</th><th>{t("status.use")}</th><th>{t("status.configuration")}</th><th>{t("status.state")}</th>
                <th>{t("status.last_response")}</th>
                <th style={{ textAlign: "right" }}>{t("status.requests_24h")}</th>
                <th style={{ textAlign: "right" }}>{t("status.p95")}</th>
                <th style={{ textAlign: "right" }}>{t("status.tokens_today")}</th>
                <th style={{ textAlign: "right" }}>{t("status.errors_24h")}</th>
              </tr></thead>
              <tbody>
                {d.ai.map((s) => (
                  <tr key={s.key}>
                    <td style={{ fontWeight: 500 }}>{t(`ai.service_${s.kind}`)}</td>
                    <td className="muted">{s.uses.map((u) => purposeLabel(t, u)).join(", ") || "—"}</td>
                    <td className="mono muted">{s.label || "—"}</td>
                    <td>{state(s.status)}{s.last_error_code && s.status !== "ok" &&
                      <div className="muted" style={{ fontSize: 11 }}>{t(`errors.${s.last_error_code}`, { defaultValue: s.last_error_code })}</div>}</td>
                    <td className="mono muted">{s.last_ok_at ? formatRelative(s.last_ok_at) : "—"}</td>
                    <td className="mono" style={{ textAlign: "right" }}>{s.requests_24h}</td>
                    <td className="mono" style={{ textAlign: "right" }}>{s.p95_ms == null ? "—" : formatSeconds(s.p95_ms)}</td>
                    <td className="mono" style={{ textAlign: "right" }}>{s.kind === "llm" ? formatNumber(s.tokens_today) : "—"}</td>
                    <td className="mono" style={{ textAlign: "right", color: s.errors_24h ? "var(--danger-text)" : undefined }}>{s.errors_24h}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {d && (
        <section className="panel">
          <div className="panel-head">{t("status.integrations")}</div>
          <div className="table-wrap">
            <table className="tbl" style={{ minWidth: 820 }}>
              <thead><tr>
                <th>{t("status.integration")}</th><th>{t("status.organization")}</th><th>{t("status.state")}</th>
                <th>{t("status.last_action")}</th>
                <th style={{ textAlign: "right" }}>{t("status.playbooks_ok_24h")}</th>
                <th style={{ textAlign: "right" }}>{t("status.playbooks_failed_24h")}</th>
              </tr></thead>
              <tbody>
                {d.integrations.map((x) => (
                  <tr key={x.id}>
                    <td style={{ fontWeight: 500 }}>{x.name}<span className="muted"> · {x.plugin_label}</span></td>
                    <td className="muted">{x.organization.name}</td>
                    <td>{state(x.status)}{x.last_error_code && x.status !== "ok" &&
                      <div className="muted" style={{ fontSize: 11 }}>{t(`errors.${x.last_error_code}`, { defaultValue: x.last_error_code })}</div>}</td>
                    <td className="mono muted">{x.last_action_at ? formatRelative(x.last_action_at) : "—"}</td>
                    <td className="mono" style={{ textAlign: "right" }}>{x.sent_24h}</td>
                    <td className="mono" style={{ textAlign: "right", color: x.failed_24h ? "var(--danger-text)" : undefined }}>{x.failed_24h}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {d.integrations.length === 0 && <div className="empty">{t("status.no_integrations")}</div>}
          </div>
        </section>
      )}

      {d && (
        <section className="panel">
          <div className="panel-head">{t("status.processing")}</div>
          <div className="table-wrap">
            <table className="tbl" style={{ minWidth: 820 }}>
              <thead><tr>
                <th>{t("status.activity")}</th><th>{t("status.state")}</th>
                <th style={{ textAlign: "right" }}>{t("status.waiting")}</th>
                <th style={{ textAlign: "right" }}>{t("status.running")}</th>
                <th style={{ textAlign: "right" }}>{t("status.failed_24h")}</th>
                <th>{t("status.oldest_waiting")}</th>
                <th>{t("status.last_done")}</th>
              </tr></thead>
              <tbody>
                {d.pipeline.map((p) => (
                  <tr key={p.name}>
                    <td style={{ fontWeight: 500 }}>{t(`status.p_${p.name}`)}</td>
                    <td>{state(p.status)}</td>
                    <td className="mono" style={{ textAlign: "right" }}>{p.waiting}</td>
                    <td className="mono" style={{ textAlign: "right" }}>{p.running ?? "—"}</td>
                    <td className="mono" style={{ textAlign: "right", color: p.failed_24h ? "var(--danger-text)" : undefined }}>{p.failed_24h}</td>
                    <td className="mono muted">{p.oldest_at ? formatRelative(p.oldest_at) : "—"}</td>
                    <td className="mono muted">{p.last_at ? formatRelative(p.last_at) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

function purposeLabel(t: (k: string, o?: Record<string, unknown>) => string, use: string): string {
  if (use.startsWith("organization:")) return t("status.use_organization", { name: use.slice("organization:".length) });
  return t(`status.use_${use}`);
}

function componentDetail(t: (k: string, o?: Record<string, unknown>) => string, c: TenantStatus["platform"][number]): string {
  if (c.name === "worker" || c.name === "scheduler") return t("status.instances", { count: c.count ?? 0 });
  if (c.name === "queue") return c.queued == null ? "—" : t("status.queue_detail", { queued: c.queued, pending: c.pending ?? 0 });
  if (c.name === "database" && c.detail) return t("status.migration", { head: c.detail.replace(/^migration /, "") });
  return c.detail ?? "—";
}

function formatSeconds(ms: number): string {
  return `${formatNumber(ms / 1000, 1)} s`;
}
