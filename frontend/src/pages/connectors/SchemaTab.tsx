import { useMutation, useQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { RowToggle } from "../../components/RowToggle";
import { formatDateTime } from "../../i18n";

interface SourceSchemaView {
  queryable: boolean;
  status: "ok" | "failed" | null;
  refreshed_at: string | null;
  attempted_at: string | null;
  error_code: string | null;
  tables: { name: string; columns: [string, string][]; has_data: boolean }[];
}

/** The source's schema as the investigation sees it: the tables it may query, which receive data, their
 *  columns. Read once a day; an administrator can ask for a new read. */
export function SchemaTab({ connectorId, canManage }: { connectorId: string; canManage: boolean }) {
  const { t } = useTranslation();
  const toast = useToast();
  const [open, setOpen] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const q = useQuery({ queryKey: ["schema", connectorId], refetchInterval: 15_000,
    queryFn: () => api.get<SourceSchemaView>(`/api/v1/connectors/${connectorId}/schema`) });
  const refresh = useMutation({
    mutationFn: () => api.post(`/api/v1/connectors/${connectorId}/schema/refresh`, {}),
    onSuccess: () => toast.success(t("schema.refresh_queued")),
  });
  const d = q.data;
  if (!d) return <ErrorAlert error={q.error} />;
  if (!d.queryable) return <section className="panel"><div className="empty">{t("schema.not_queryable")}</div></section>;
  const withData = d.tables.filter((x) => x.has_data).length;
  const shown = all ? d.tables : d.tables.filter((x) => x.has_data);
  return (
    <section className="panel" style={{ overflow: "hidden" }}>
      <div className="panel-head">
        {t("schema.title")}
        <span className="ph-right muted">
          {d.status === null ? t("schema.never") : t("schema.summary", { with: withData, total: d.tables.length, when: formatDateTime(d.refreshed_at) })}
          {d.status === "failed" && <span className="tag danger" style={{ marginLeft: 8 }}>{t("schema.failed", { code: t(`errors.${d.error_code}`, { defaultValue: d.error_code ?? "" }) })}</span>}
        </span>
        {canManage && <button className="btn small" type="button" disabled={refresh.isPending} onClick={() => refresh.mutate()}>{t("schema.refresh")}</button>}
      </div>
      <ErrorAlert error={refresh.error} />
      <p className="muted" style={{ margin: 0, padding: "10px 16px", fontSize: 12 }}>{t("schema.hint")}</p>
      {d.tables.length > 0 && (
        <>
          <label className="check" style={{ padding: "0 16px 8px" }}>
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> {t("schema.show_empty")}</label>
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>{t("schema.table")}</th><th>{t("schema.data")}</th><th style={{ textAlign: "right" }}>{t("schema.columns")}</th></tr></thead>
              <tbody>
                {shown.map((x) => (
                  <Fragment key={x.name}>
                    <tr className="clickable" onClick={() => setOpen(open === x.name ? null : x.name)}>
                      <td><RowToggle className="mono" open={open === x.name}>{x.name}</RowToggle></td>
                      <td>{x.has_data ? t("schema.has_data") : <span className="muted">{t("schema.no_data")}</span>}</td>
                      <td className="mono" style={{ textAlign: "right" }}>{x.columns.length}</td>
                    </tr>
                    {open === x.name && (
                      <tr><td colSpan={3} className="mono muted" style={{ whiteSpace: "normal", fontSize: 12 }}>
                        {x.columns.map(([n, ty]) => `${n}: ${ty}`).join(" · ")}</td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
