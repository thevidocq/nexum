import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { readAgainOnConflict } from "../../components/conflict";
import { ErrorAlert } from "../../components/Feedback";
import { PageHead } from "../../layouts/Shell";
import type { IntegrationPlugin } from "./api";

interface PlatformView { plugins: IntegrationPlugin[]; allow_private: boolean; version: number }

/** Super Admin: which installed integration types Tenant Admins may configure for their organizations, and private
 *  network addresses (as in Mentis). */
export function PlatformIntegrations() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const view = useQuery({ queryKey: ["platform-integrations"], queryFn: () => api.get<PlatformView>("/api/v1/platform/integrations") });
  const save = useMutation({
    mutationFn: (body: { enabled: string[]; allow_private: boolean }) =>
      api.put<PlatformView>("/api/v1/platform/integrations", { version: view.data!.version, ...body }),
    onSuccess: (v) => qc.setQueryData(["platform-integrations"], v),
    onError: readAgainOnConflict(qc, ["platform-integrations"]),
  });
  const v = view.data;
  const enabled = v ? v.plugins.filter((p) => p.enabled).map((p) => p.name) : [];
  const toggle = (p: IntegrationPlugin) =>
    save.mutate({ enabled: p.enabled ? enabled.filter((n) => n !== p.name) : [...enabled, p.name], allow_private: v!.allow_private });

  return (
    <>
      <PageHead crumb={t("nav.platform")} title={t("integrations.platform_title")} />
      <ErrorAlert error={view.error ?? save.error} />
      <p className="hint" style={{ marginTop: 0 }}>{t("integrations.platform_intro")}</p>
      {v && (
        <section className="panel">
          <div className="panel-head">{t("integrations.types")}</div>
          <div className="table-wrap">
            <table className="tbl" style={{ minWidth: 720 }}>
              <thead><tr><th>{t("integrations.product")}</th><th>{t("integrations.type")}</th><th>{t("integrations.operations")}</th>
                <th>{t("integrations.instances")}</th><th>{t("integrations.enabled")}</th></tr></thead>
              <tbody>
                {v.plugins.map((p) => (
                  <tr key={p.name}>
                    <td><div style={{ fontWeight: 500 }}>{p.label}</div><div className="hint">{p.vendor} · v{p.version}</div></td>
                    <td className="muted">{t(`integrations.type_${p.type}`, { defaultValue: p.type })}</td>
                    <td className="hint">{p.operations.map((o) => o.label).join(" · ")}</td>
                    <td className="mono">{p.instances ?? 0}</td>
                    <td><input type="checkbox" aria-label={p.label} checked={!!p.enabled} disabled={save.isPending} onChange={() => toggle(p)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {v.plugins.length === 0 && <div className="empty">{t("integrations.none_installed")}</div>}
          </div>
        </section>
      )}
      {v && (
        <section className="panel">
          <div className="panel-head">{t("integrations.private_title")}</div>
          <div className="panel-body">
            <label className="check"><input type="checkbox" checked={v.allow_private} disabled={save.isPending}
              onChange={(e) => save.mutate({ enabled, allow_private: e.target.checked })} /> {t("integrations.private_label")}</label>
            <p className="hint">{t("integrations.private_hint")}</p>
          </div>
        </section>
      )}
    </>
  );
}
