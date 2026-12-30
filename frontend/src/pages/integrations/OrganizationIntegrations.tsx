import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { readAgainOnConflict } from "../../components/conflict";
import { ErrorAlert, useErrorText } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Modal } from "../../components/Modal";
import { orgBase, useOrganizationIntegrations, type Integration } from "./api";
import { IntegrationDialog } from "./IntegrationDialog";
import { TryLookup } from "./TryLookup";
import { testAnswer } from "./words";

/** The organization's integrations (ticketing, EDR, identity), read only, used by the investigation: add, edit,
 *  test, try a lookup, turn off, delete (the Mentis integrations page, per organization). */
export function OrganizationIntegrations({ orgId, canManage, adding, onAdded }: {
  orgId: string; canManage: boolean; adding: boolean; onAdded: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const data = useOrganizationIntegrations(orgId);
  const [editing, setEditing] = useState<Integration | null>(null);
  const [trying, setTrying] = useState<Integration | null>(null);
  const [deleting, setDeleting] = useState<Integration | null>(null);
  const [tests, setTests] = useState<Record<string, { ok: boolean; detail: string } | "running">>({});
  const reload = () => void qc.invalidateQueries({ queryKey: ["integrations", orgId] });
  const toggle = useMutation({
    mutationFn: (i: Integration) => api.patch(`${orgBase(orgId)}/${i.id}`, { version: i.version, enabled: !i.enabled }),
    onSuccess: reload,
    onError: readAgainOnConflict(qc, ["integrations", orgId]),
  });
  const remove = useMutation({
    mutationFn: (i: Integration) => api.del(`${orgBase(orgId)}/${i.id}`),
    onSuccess: () => { setDeleting(null); reload(); },
  });
  const errorText = useErrorText();
  const test = async (i: Integration) => {
    setTests((x) => ({ ...x, [i.id]: "running" }));
    try {
      const r = await api.post<{ ok: boolean; detail: string }>(`${orgBase(orgId)}/${i.id}/test`);
      setTests((x) => ({ ...x, [i.id]: r }));
    } catch (e) {
      setTests((x) => ({ ...x, [i.id]: { ok: false, detail: errorText(e) } }));
    }
  };
  const d = data.data;
  const pluginOf = (i: Integration) => d?.plugins.find((p) => p.name === i.plugin);

  return (
    <section className="panel">
      <div className="panel-head">{t("integrations.title")}</div>
      <ErrorAlert error={data.error ?? toggle.error} />
      <p className="hint panel-note">{t("integrations.intro")}</p>
      {d && d.plugins.length === 0 && <div className="empty">{t("integrations.none_enabled")}</div>}
      {d && d.plugins.length > 0 && d.integrations.length === 0 && <div className="empty">{t("integrations.none")}</div>}
      {d && d.integrations.length > 0 && (
        <div className="table-wrap">
          <table className="tbl" style={{ minWidth: 720 }}>
            <thead><tr><th>{t("integrations.name")}</th><th>{t("integrations.product")}</th><th>{t("integrations.type")}</th>
              <th>{t("common.status")}</th><th>{t("integrations.last_test")}</th>{canManage && <th><span className="sr-only">{t("common.actions")}</span></th>}</tr></thead>
            <tbody>
              {d.integrations.map((i) => {
                const r = tests[i.id];
                return (
                  <tr key={i.id}>
                    <td style={{ fontWeight: 500 }}>{i.name}</td>
                    <td>{i.product}</td>
                    <td className="muted">{i.type ? t(`integrations.type_${i.type}`, { defaultValue: i.type }) : "—"}</td>
                    <td>{!i.available ? <span className="warn-text">{t("integrations.type_off")}</span>
                      : i.enabled ? t("common.active_f") : t("common.inactive_f")}</td>
                    <td>{r === "running" ? <span className="muted with-spinner"><span className="spinner" aria-hidden="true" />{t("integrations.testing")}</span>
                      : r ? <span className="sev"><span className={`dot ${r.ok ? "healthy" : "failing"}`} aria-hidden="true" />{testAnswer(r.detail, t)}</span> : "—"}</td>
                    {canManage && (
                      <td className="row-actions">
                        <button className="btn small" type="button" disabled={!i.available || r === "running"} onClick={() => void test(i)}>{t("integrations.test")}</button>
                        <button className="btn small" type="button" disabled={!i.available || !pluginOf(i)} onClick={() => setTrying(i)}>{t("integrations.try")}</button>
                        <button className="btn small" type="button" disabled={!i.available || toggle.isPending} onClick={() => toggle.mutate(i)}>
                          {i.enabled ? t("integrations.turn_off") : t("integrations.turn_on")}</button>
                        <button className="icon-btn" type="button" disabled={!pluginOf(i)} title={t("common.edit")} aria-label={t("common.edit")} onClick={() => setEditing(i)}><Icon name="pencil" size={16} /></button>
                        <button className="icon-btn danger" type="button" title={t("common.delete")} aria-label={t("common.delete")} onClick={() => setDeleting(i)}><Icon name="x" size={16} /></button>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {d && (adding || editing) && (
        <IntegrationDialog orgId={orgId} plugins={d.plugins} editing={editing}
          onClose={() => { setEditing(null); onAdded(); }} />
      )}
      {trying && pluginOf(trying) && <TryLookup orgId={orgId} integration={trying} plugin={pluginOf(trying)!} onClose={() => setTrying(null)} />}
      {deleting && (
        <Modal title={t("integrations.delete_title", { name: deleting.name })} onClose={() => setDeleting(null)}
          footer={<>
            <button className="btn" type="button" onClick={() => setDeleting(null)}>{t("common.cancel")}</button>
            <button className="btn danger" type="button" disabled={remove.isPending} onClick={() => remove.mutate(deleting)}>{t("common.delete")}</button>
          </>}>
          <ErrorAlert error={remove.error} />
          <p style={{ margin: 0 }}>{t("integrations.delete_text")}</p>
        </Modal>
      )}
    </section>
  );
}
