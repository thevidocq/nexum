import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { readAgainOnConflict } from "../../components/conflict";
import { ErrorAlert } from "../../components/Feedback";
import { Modal } from "../../components/Modal";
import { orgBase, type ConfigValues, type Integration, type IntegrationPlugin } from "./api";
import { ConfigForm, defaults, payload } from "./ConfigForm";

/** Add an integration (choose the type, then fill its form) or edit one (as in Mentis). */
export function IntegrationDialog({ orgId, plugins, editing, onClose }: {
  orgId: string; plugins: IntegrationPlugin[]; editing: Integration | null; onClose: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [pluginName, setPluginName] = useState(editing?.plugin ?? plugins[0]?.name ?? "");
  const plugin = plugins.find((p) => p.name === pluginName);
  const [name, setName] = useState(editing?.name ?? "");
  const [values, setValues] = useState<ConfigValues>(editing ? { ...editing.config } : plugin ? defaults(plugin) : {});
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: () => {
      const config = payload(plugin!, values, secrets);
      return editing
        ? api.patch<Integration>(`${orgBase(orgId)}/${editing.id}`, { version: editing.version, name: name.trim(), config })
        : api.post<Integration>(orgBase(orgId), { plugin: plugin!.name, name: name.trim(), config });
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["integrations", orgId] }); onClose(); },
    onError: readAgainOnConflict(qc, ["integrations", orgId]),
  });
  const choose = (p: string) => {
    setPluginName(p);
    const pl = plugins.find((x) => x.name === p);
    setValues(pl ? defaults(pl) : {});
    setSecrets({});
  };
  const submit = (e: FormEvent) => { e.preventDefault(); if (plugin && name.trim()) save.mutate(); };

  return (
    <Modal title={editing ? editing.name : t("integrations.add")} onClose={onClose}
      footer={<>
        <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
        <button type="submit" form="integration-form" className="btn primary" disabled={save.isPending || !plugin || !name.trim()}>
          {t("common.save")}</button>
      </>}>
      <form id="integration-form" style={{ display: "flex", flexDirection: "column", gap: 14 }} onSubmit={submit}>
        <ErrorAlert error={save.error} />
        {!editing && (
          <label className="field"><span>{t("integrations.type")}</span>
            <select className="input" value={pluginName} onChange={(e) => choose(e.target.value)}>
              {plugins.map((p) => <option key={p.name} value={p.name}>{p.label} · {t(`integrations.type_${p.type}`, { defaultValue: p.type })}</option>)}
            </select>
            {plugin && <span className="hint">{plugin.description}</span>}
          </label>
        )}
        <label className="field"><span>{t("integrations.name")} *</span>
          <input className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)}
            placeholder={plugin ? `${plugin.label}` : ""} /></label>
        {plugin ? (
          <ConfigForm plugin={plugin} values={values} secrets={secrets} stored={editing?.secrets_set}
            onChange={(k, v) => setValues((x) => ({ ...x, [k]: v }))} onSecret={(k, v) => setSecrets((x) => ({ ...x, [k]: v }))} />
        ) : <div className="hint">{t("integrations.type_disabled")}</div>}
        <p className="hint" style={{ margin: 0 }}>{t("integrations.read_only_note")}</p>
      </form>
    </Modal>
  );
}
