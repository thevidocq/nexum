import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { Connector, Health } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { HealthLabel } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { formatDateTime, formatDuration, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";

export function health(c: Connector): Health {
  return c.enabled ? c.state?.health ?? "unknown" : "disabled";
}

export function ConnectorList() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"), refetchInterval: 30_000 });
  const all = q.data ?? [];
  const count = (h: Health) => all.filter((c) => health(c) === h).length;

  return (
    <>
      <PageHead crumb={t("nav.integrations")} title={t("connectors.title")}>
        {can("connector.manage") && (
          <Link className="btn primary" to="/connectors/new"><Icon name="plus" /> {t("connectors.new")}</Link>
        )}
      </PageHead>
      <section className="summary-grid" aria-label={t("connectors.summary")}>
        <div className="panel stat"><div className="muted" style={{ fontSize: 12 }}>{t("connectors.total")}</div><div className="v">{all.length}</div></div>
        <div className="panel stat"><div className="muted" style={{ fontSize: 12 }}>{t("health.healthy")}</div><div className="v" style={{ color: "var(--ok-text)" }}>{count("healthy")}</div></div>
        <div className="panel stat"><div className="muted" style={{ fontSize: 12 }}>{t("health.degraded")}</div><div className="v" style={{ color: "var(--warn)" }}>{count("degraded")}</div></div>
        <div className="panel stat"><div className="muted" style={{ fontSize: 12 }}>{t("health.failing")}</div><div className="v" style={{ color: "var(--danger-text)" }}>{count("failing")}</div></div>
        <div className="panel stat"><div className="muted" style={{ fontSize: 12 }}>{t("connectors.alarms_24h")}</div><div className="v">{all.reduce((n, c) => n + c.alarms_24h, 0)}</div></div>
      </section>
      <section className="panel" style={{ overflow: "hidden" }}>
        <ErrorAlert error={q.error} />
        <div className="table-wrap">
          <table className="tbl" style={{ minWidth: 960 }}>
            <thead>
              <tr>
                <th>{t("connectors.health")}</th><th>{t("connectors.name")}</th><th>{t("alarm.organization")}</th>
                <th>{t("connectors.type")}</th><th style={{ textAlign: "right" }}>{t("connectors.interval")}</th>
                <th style={{ textAlign: "right" }}>{t("connectors.lag")}</th><th style={{ textAlign: "right" }}>{t("connectors.alarms_24h")}</th>
                <th>{t("connectors.last_success")}</th>
              </tr>
            </thead>
            <tbody>
              {all.map((c) => (
                <tr key={c.id} className="clickable" onClick={() => navigate(`/connectors/${c.id}`)}>
                  <td><HealthLabel health={health(c)} /></td>
                  <td className="mono" style={{ fontWeight: 500 }}><Link to={`/connectors/${c.id}`}>{c.name}</Link></td>
                  <td>{c.organization.name}</td>
                  <td>{t(`connector_types.${c.type}`, { defaultValue: c.type })}{c.simulated && <span className="muted"> · {t("common.simulated")}</span>}</td>
                  <td className="mono" style={{ textAlign: "right" }}>{formatDuration(c.poll_interval_s * 1000)}</td>
                  <td className="mono" style={{ textAlign: "right" }}>{formatDuration(c.state?.last_ingestion_lag_ms)}</td>
                  <td className="mono" style={{ textAlign: "right" }}>{c.alarms_24h}</td>
                  <td className="mono muted" title={formatDateTime(c.state?.last_success_at)}>{formatRelative(c.state?.last_success_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {q.data && all.length === 0 && <div className="empty">{t("connectors.empty")}</div>}
        </div>
        {all.some((c) => c.state?.last_error_code && health(c) !== "healthy") && (
          <div style={{ padding: "12px 16px", borderTop: "1px solid var(--border)", display: "flex", flexDirection: "column", gap: 6, fontSize: 12 }}>
            {all.filter((c) => c.state?.last_error_code && health(c) !== "healthy" && health(c) !== "disabled").map((c) => (
              <div key={c.id} style={{ color: health(c) === "failing" ? "var(--danger-text)" : "var(--warn)" }}>
                <span className="mono">{c.name}</span> · {t(`errors.${c.state!.last_error_code}`, { defaultValue: c.state!.last_error_code ?? "" })}
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  );
}
