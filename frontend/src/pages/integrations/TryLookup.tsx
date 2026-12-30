import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { ErrorAlert } from "../../components/Feedback";
import { Modal } from "../../components/Modal";
import { orgBase, type Integration, type IntegrationPlugin, type LookupRecord } from "./api";
import { RecordList } from "./RecordList";

/** The reasons Nexum itself gives. Of the others the system asked says its own, which is what is checked here. */
const SAID = new Set(["internal_value", "invalid_arguments"]);

/** *Try a lookup*: runs one read operation, to check credentials, permissions and field mapping (as in Mentis). */
export function TryLookup({ orgId, integration, plugin, onClose }: {
  orgId: string; integration: Integration; plugin: IntegrationPlugin; onClose: () => void;
}) {
  const { t } = useTranslation();
  const [op, setOp] = useState(plugin.operations[0]?.name ?? "");
  const operation = plugin.operations.find((o) => o.name === op);
  const [args, setArgs] = useState<Record<string, string>>({});
  const run = useMutation({
    mutationFn: () => api.post<{ ok: boolean; detail: string; code?: string; shortened?: boolean; records: LookupRecord[] }>(
      `${orgBase(orgId)}/${integration.id}/lookup`, { operation: op, args }),
  });
  const submit = (e: FormEvent) => { e.preventDefault(); if (operation) run.mutate(); };
  const r = run.data;
  return (
    <Modal title={t("integrations.try_title", { name: integration.name })} onClose={onClose}
      footer={<button type="button" className="btn" onClick={onClose}>{t("common.close")}</button>}>
      <form style={{ display: "flex", flexDirection: "column", gap: 14 }} onSubmit={submit}>
        <label className="field"><span>{t("integrations.lookup")}</span>
          <select className="input" value={op} onChange={(e) => { setOp(e.target.value); setArgs({}); run.reset(); }}>
            {plugin.operations.map((o) => <option key={o.name} value={o.name}>{o.label}</option>)}
          </select>
          {operation && <span className="hint">{operation.description}</span>}
        </label>
        {operation && Object.entries(operation.params).map(([k, d]) => (
          <label key={k} className="field"><span>{d}</span>
            <input className="input mono" value={args[k] ?? ""} maxLength={253} onChange={(e) => setArgs((a) => ({ ...a, [k]: e.target.value }))} />
          </label>
        ))}
        <div><button className="btn primary" type="submit" disabled={run.isPending}>{t("integrations.run")}</button></div>
      </form>
      <ErrorAlert error={run.error} />
      {r && (
        <div style={{ marginTop: 14 }}>
          <div className="sev"><span className={`dot ${r.ok ? "healthy" : "failing"}`} aria-hidden="true" />
            <span className="wrap-any">{r.ok ? t("investigation.found", { count: r.records.length })
              : SAID.has(r.code ?? "") ? t(`errors.${r.code}`) : t("integrations.lookup_failed")}</span></div>
          {!r.ok && !SAID.has(r.code ?? "") && <p className="hint wrap-any">{r.detail}</p>}
          {r.shortened && <p className="hint">{t("integrations.shortened")}</p>}
          <RecordList records={r.records} />
        </div>
      )}
      {run.isPending && <span className="muted with-spinner"><span className="spinner" aria-hidden="true" />{t("integrations.running")}</span>}
    </Modal>
  );
}
