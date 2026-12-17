import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { ConnectorErrorRow, ConnectorRun, QuarantineRow } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime, formatDuration } from "../../i18n";

const STATUS_CLASS: Record<ConnectorRun["status"], string> = {
  running: "", succeeded: "", partial: "warn", failed: "danger", skipped: "",
};

export function RunsTab({ connectorId }: { connectorId: string }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["runs", connectorId], queryFn: () => api.get<ConnectorRun[]>(`/api/v1/connectors/${connectorId}/runs`), refetchInterval: 15_000 });
  return (
    <section className="panel" style={{ overflow: "hidden" }}>
      <ErrorAlert error={q.error} />
      <div className="table-wrap">
        <table className="tbl" style={{ minWidth: 980 }}>
          <thead>
            <tr>
              <th>{t("runs.started")}</th><th>{t("runs.kind")}</th><th>{t("common.status")}</th>
              <th style={{ textAlign: "right" }}>{t("runs.duration")}</th><th style={{ textAlign: "right" }}>{t("runs.fetched")}</th>
              <th style={{ textAlign: "right" }}>{t("runs.created")}</th><th style={{ textAlign: "right" }}>{t("runs.updated")}</th>
              <th style={{ textAlign: "right" }}>{t("runs.filtered")}</th><th style={{ textAlign: "right" }}>{t("runs.quarantined")}</th>
              <th style={{ textAlign: "right" }}>{t("runs.http")}</th><th>{t("runs.error")}</th>
            </tr>
          </thead>
          <tbody>
            {q.data?.map((r) => (
              <tr key={r.id}>
                <td className="mono muted">{formatDateTime(r.started_at)}</td>
                <td>{t(`runs.kind_${r.kind}`)}</td>
                <td><span className={`tag ${STATUS_CLASS[r.status]}`}>{t(`runs.status_${r.status}`)}</span></td>
                <td className="mono" style={{ textAlign: "right" }}>{formatDuration(r.duration_ms)}</td>
                <td className="mono" style={{ textAlign: "right" }}>{r.fetched}</td>
                <td className="mono" style={{ textAlign: "right" }}>{r.created}</td>
                <td className="mono" style={{ textAlign: "right" }}>{r.updated}</td>
                <td className="mono" style={{ textAlign: "right" }}>{r.filtered}</td>
                <td className="mono" style={{ textAlign: "right", color: r.quarantined ? "var(--warn)" : undefined }}>{r.quarantined}</td>
                <td className="mono muted" style={{ textAlign: "right" }}>{r.http_calls}{r.rate_limited ? ` · 429×${r.rate_limited}` : ""}</td>
                <td style={{ color: "var(--danger-text)" }}>{r.error_code ? t(`errors.${r.error_code}`, { defaultValue: r.error_code }) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {q.data?.length === 0 && <div className="empty">{t("runs.empty")}</div>}
      </div>
    </section>
  );
}

export function ErrorsTab({ connectorId }: { connectorId: string }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["run-errors", connectorId], queryFn: () => api.get<ConnectorErrorRow[]>(`/api/v1/connectors/${connectorId}/errors`) });
  return (
    <section className="panel" style={{ overflow: "hidden" }}>
      <ErrorAlert error={q.error} />
      <div className="table-wrap">
        <table className="tbl" style={{ minWidth: 900 }}>
          <thead>
            <tr><th>{t("audit.time")}</th><th>{t("runs.operation")}</th><th>{t("runs.endpoint")}</th><th>HTTP</th>
              <th>{t("runs.vendor_code")}</th><th>{t("runs.error")}</th><th>{t("runs.attempt")}</th></tr>
          </thead>
          <tbody>
            {q.data?.map((e) => (
              <tr key={e.id}>
                <td className="mono muted">{formatDateTime(e.ts)}</td>
                <td className="mono">{e.operation}</td>
                <td className="mono muted" style={{ maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={e.endpoint ?? ""}>{e.endpoint ?? "—"}</td>
                <td className="mono">{e.http_status ?? "—"}</td>
                <td className="mono muted">{e.vendor_code ?? "—"}</td>
                <td>{t(`errors.${e.error_code}`, { defaultValue: e.error_code })}</td>
                <td className="mono">{e.attempt}{e.will_retry ? ` · ${t("runs.will_retry")}` : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {q.data?.length === 0 && <div className="empty">{t("runs.no_errors")}</div>}
      </div>
    </section>
  );
}

export function QuarantineTab({ connectorId }: { connectorId: string }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["quarantine", connectorId], queryFn: () => api.get<QuarantineRow[]>(`/api/v1/connectors/${connectorId}/quarantine`) });
  return (
    <section className="panel" style={{ overflow: "hidden" }}>
      <div className="panel-body muted" style={{ fontSize: 12 }}>{t("runs.quarantine_hint")}</div>
      <ErrorAlert error={q.error} />
      <div className="table-wrap">
        <table className="tbl">
          <thead><tr><th>{t("runs.last_seen")}</th><th>{t("alarm.reference")}</th><th>{t("runs.reason")}</th>
            <th style={{ textAlign: "right" }}>{t("runs.occurrences")}</th></tr></thead>
          <tbody>
            {q.data?.map((x) => (
              <tr key={x.id}>
                <td className="mono muted">{formatDateTime(x.last_seen_at)}</td>
                <td className="mono">{x.external_id ?? "—"}</td>
                <td className="mono" style={{ fontSize: 12, whiteSpace: "pre-wrap" }}>{x.error}</td>
                <td className="mono" style={{ textAlign: "right" }}>{x.occurrences}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {q.data?.length === 0 && <div className="empty">{t("runs.no_quarantine")}</div>}
      </div>
    </section>
  );
}
