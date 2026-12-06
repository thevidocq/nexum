import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { AiUsage, Connector } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert } from "../../components/Feedback";
import { SourcesTable, sourceCounts } from "../../components/SourcesTable";
import { formatTime } from "../../i18n";
import { PageHead } from "../../layouts/Shell";

/** System status of the tenant: sources by organization and AI services. Read only for analysts;
 *  administrators open a source's configuration from its row. */
export function SystemStatus() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"), refetchInterval: 30_000 });
  const ai = useQuery({ queryKey: ["ai-usage"], queryFn: () => api.get<AiUsage>("/api/v1/ai/usage"), refetchInterval: 30_000 });
  const all = q.data ?? [];
  const n = sourceCounts(all);
  const stats: [string, number, string?][] = [
    [t("sources.total"), n.total], [t("sources.n_healthy"), n.healthy],
    [t("sources.n_degraded"), n.degraded, n.degraded ? "var(--warn)" : undefined],
    [t("sources.n_failing"), n.failing, n.failing ? "var(--danger-text)" : undefined],
    [t("sources.alarms_received_24h"), n.alarms],
  ];

  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("status.title")} />
      <div className="meta-line" style={{ marginTop: -6 }}>
        {q.dataUpdatedAt > 0 && <span>{t("status.updated_at", { time: formatTime(new Date(q.dataUpdatedAt).toISOString()) })}</span>}
        <span>{t("status.refresh")}</span>
      </div>
      <ErrorAlert error={q.error} />
      <section className="summary-grid" aria-label={t("status.summary")}>
        {stats.map(([label, v, color]) => (
          <div key={label} className="panel stat"><div className="muted" style={{ fontSize: 12 }}>{label}</div><div className="v" style={{ color }}>{v}</div></div>
        ))}
      </section>
      <section className="panel">
        <div className="panel-head">{t("status.sources")}</div>
        <SourcesTable sources={all} groupByOrganization
          onOpen={can("connector.manage") ? (c) => navigate(`/organizations/${c.organization.id}/sources/${c.id}`) : undefined} />
      </section>
      <section className="panel">
        <div className="panel-head">{t("status.ai_services")}</div>
        <ErrorAlert error={ai.error} />
        <div className="table-wrap">
          <table className="tbl" style={{ minWidth: 640 }}>
            <thead>
              <tr>
                <th>{t("status.service")}</th><th>{t("status.configuration")}</th>
                <th style={{ textAlign: "right" }}>{t("status.requests_24h")}</th>
                <th style={{ textAlign: "right" }}>{t("status.p95")}</th>
                <th style={{ textAlign: "right" }}>{t("status.tokens_today")}</th>
                <th style={{ textAlign: "right" }}>{t("status.errors_24h")}</th>
              </tr>
            </thead>
            <tbody>
              {ai.data?.services.map((s) => (
                <tr key={s.key}>
                  <td style={{ fontWeight: 500 }}>{t(`ai.service_${s.kind}`)}</td>
                  <td className="muted">{s.label}</td>
                  <td className="mono" style={{ textAlign: "right" }}>{s.requests_24h}</td>
                  <td className="mono" style={{ textAlign: "right" }}>{s.p95_ms == null ? "—" : `${(s.p95_ms / 1000).toFixed(1)} s`}</td>
                  <td className="mono" style={{ textAlign: "right" }}>
                    {s.kind === "llm" ? `${s.tokens_today.toLocaleString()}${s.tokens_limit ? ` / ${s.tokens_limit.toLocaleString()}` : ""}` : "—"}
                  </td>
                  <td className="mono" style={{ textAlign: "right", color: s.errors_24h ? "var(--danger-text)" : undefined }}>{s.errors_24h}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {ai.data && ai.data.services.length === 0 && <div className="empty">{t("status.no_ai")}</div>}
        </div>
      </section>
    </>
  );
}
