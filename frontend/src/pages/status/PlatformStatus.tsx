import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { PlatformStatus as Status } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { formatRelative, formatDateTime } from "../../i18n";
import { PageHead } from "../../layouts/Shell";

/** System status of the platform (super admin): internal components, running instances, sources per tenant. */
export function PlatformStatus() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["platform-status"], queryFn: () => api.get<Status>("/api/v1/platform/status"), refetchInterval: 30_000 });
  const d = q.data;
  const state = (s: string) => (
    <span className="sev"><span className={`dot ${s === "ok" ? "healthy" : "failing"}`} aria-hidden="true" />{t(`status.component_${s}`, { defaultValue: s })}</span>
  );
  return (
    <>
      <PageHead crumb={t("nav.platform")} title={t("status.title")} />
      {d && (
        <div className="meta-line" style={{ marginTop: -6 }}>
          <span>{t("status.updated_at", { time: formatDateTime(d.generated_at) })}</span>
          <span>{t("status.refresh")}</span>
        </div>
      )}
      <ErrorAlert error={q.error} />
      {d && (
        <>
          <section className="panel">
            <div className="panel-head">{t("status.components")}</div>
            <div className="table-wrap">
              <table className="tbl">
                <thead><tr><th>{t("status.component")}</th><th>{t("status.state")}</th><th>{t("status.detail")}</th></tr></thead>
                <tbody>
                  {d.components.map((c) => (
                    <tr key={c.name}>
                      <td style={{ fontWeight: 500 }}>{t(`status.c_${c.name}`, { defaultValue: c.name })}</td>
                      <td>{state(c.status)}</td>
                      <td className="mono muted">{c.name === "worker" || c.name === "scheduler" ? t("status.instances", { count: Number(c.detail) })
                        : c.name === "database" && c.detail ? t("status.migration", { head: c.detail.replace(/^migration /, "") }) : c.detail ?? "—"}</td>
                    </tr>
                  ))}
                  <tr>
                    <td style={{ fontWeight: 500 }}>{t("status.c_queue")}</td>
                    <td>{d.jobs.queued == null ? state("failing") : state("ok")}</td>
                    <td className="mono muted">{d.jobs.queued == null ? "—" : t("status.queue_detail", { queued: d.jobs.queued, pending: d.jobs.pending ?? 0 })}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
          <section className="panel">
            <div className="panel-head">{t("status.running_instances")}</div>
            <div className="table-wrap">
              <table className="tbl" style={{ minWidth: 560 }}>
                <thead><tr><th>{t("status.service")}</th><th>{t("status.instance")}</th><th>{t("status.version")}</th><th>{t("status.last_seen")}</th></tr></thead>
                <tbody>
                  {d.instances.map((i) => (
                    <tr key={`${i.service}:${i.instance}`}>
                      <td>{t(`status.c_${i.service}`)}{i.leader ? ` · ${t("status.leader")}` : ""}</td>
                      <td className="mono muted">{i.instance}</td>
                      <td className="mono">{i.version}</td>
                      <td className="mono muted">{formatRelative(i.seen_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {d.instances.length === 0 && <div className="empty">{t("status.no_instances")}</div>}
            </div>
          </section>
          <section className="panel">
            <div className="panel-head">{t("status.tenants")}</div>
            <div className="table-wrap">
              <table className="tbl" style={{ minWidth: 640 }}>
                <thead><tr>
                  <th>{t("nav.tenants")}</th><th style={{ textAlign: "right" }}>{t("sources.total")}</th>
                  <th style={{ textAlign: "right" }}>{t("health.healthy")}</th><th style={{ textAlign: "right" }}>{t("health.degraded")}</th>
                  <th style={{ textAlign: "right" }}>{t("health.failing")}</th><th style={{ textAlign: "right" }}>{t("sources.alarms_24h")}</th>
                </tr></thead>
                <tbody>
                  {d.tenants.map((x) => (
                    <tr key={x.id}>
                      <td style={{ fontWeight: 500 }}>{x.name}{x.simulated && <span className="muted"> · {t("common.simulated")}</span>}</td>
                      <td className="mono" style={{ textAlign: "right" }}>{x.sources}</td>
                      <td className="mono" style={{ textAlign: "right" }}>{x.healthy}</td>
                      <td className="mono" style={{ textAlign: "right", color: x.degraded ? "var(--warn)" : undefined }}>{x.degraded}</td>
                      <td className="mono" style={{ textAlign: "right", color: x.failing ? "var(--danger-text)" : undefined }}>{x.failing}</td>
                      <td className="mono" style={{ textAlign: "right" }}>{x.alarms_24h}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  );
}
