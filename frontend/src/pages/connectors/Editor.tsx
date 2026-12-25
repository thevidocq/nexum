import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Connector, ConnectorRun, ConnectorType, Organization, Severity } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { HealthLabel, newKey, SEVERITIES } from "../../components/AlarmBits";
import { readAgainOnConflict } from "../../components/conflict";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { rebase } from "../ai/draft";
import { IntInput } from "../ai/IntInput";
import { health } from "./health";
import { SecretInput } from "../../components/SecretInput";
import { ErrorsTab, QuarantineTab, RunsTab } from "./Runs";
import { SchemaTab } from "./SchemaTab";

type Tab = "config" | "runs" | "errors" | "quarantine" | "schema";

interface FormState {
  name: string;
  organization_id: string;
  enabled: boolean;
  settings: Record<string, string>;
  poll_interval_s: number;
  min_severity: Severity;
  severity_map: Record<string, Severity>;
  import_closed: boolean;
  initial_lookback_hours: number;
}

/** The form of a source as the server has it; a secret is never read back. */
function formOf(spec: ConnectorType, connector: Connector | null, organizationId: string): FormState {
  return {
    name: connector?.name ?? "", organization_id: organizationId, enabled: connector?.enabled ?? true,
    settings: Object.fromEntries(spec.fields.map((f) => [f.name, f.kind === "secret" ? "" : String(connector?.settings[f.name] ?? f.default ?? "")])),
    poll_interval_s: connector?.poll_interval_s ?? 60, min_severity: connector?.min_severity ?? "low",
    severity_map: connector?.severity_map ?? spec.default_severity_map, import_closed: connector?.import_closed ?? false,
    initial_lookback_hours: connector?.initial_lookback_hours ?? 24,
  };
}

/** What is being written, field by field (each setting and each severity on its own), over the new values. */
function rebaseForm(form: FormState, before: FormState, now: FormState): FormState {
  const parts = ({ settings, severity_map, ...general }: FormState) => ({ general, settings, severity_map });
  const { general, settings, severity_map } = rebase(parts(form), parts(before), parts(now));
  return { ...general, settings, severity_map };
}

export function ConnectorEditor() {
  const { orgId = "", id } = useParams();
  const isNew = !id || id === "new";
  const { t } = useTranslation();
  const { can } = useAuth();
  const [tab, setTab] = useState<Tab>("config");
  const connector = useQuery({ queryKey: ["connector", id], queryFn: () => api.get<Connector>(`/api/v1/connectors/${id}`), enabled: !isNew });
  const org = useQuery({ queryKey: ["organization", orgId], queryFn: () => api.get<Organization>(`/api/v1/organizations/${orgId}`) });
  const c = connector.data;

  return (
    <>
      <PageHead
        crumb={<><Link to="/organizations">{t("organizations.title")}</Link> / <Link to={`/organizations/${orgId}?tab=sources`}>{org.data?.name ?? "…"}</Link></>}
        title={isNew ? t("sources.add") : c?.name ?? "…"}>
        {c && <HealthLabel health={health(c)} />}
      </PageHead>
      {c && (
        <div className="meta-line" style={{ marginTop: -6 }}>
          <span>{t(`connector_types.${c.type}`, { defaultValue: c.type })}</span>
          {c.simulated && <span>{t("common.simulated")}</span>}
        </div>
      )}
      {!isNew && (
        <div className="tabs" role="tablist">
          {(["config", "runs", "errors", "quarantine", "schema"] as Tab[]).map((x) => (
            <button key={x} role="tab" type="button" aria-selected={tab === x} onClick={() => setTab(x)}>{t(`connectors.tab_${x}`)}</button>
          ))}
        </div>
      )}
      <ErrorAlert error={connector.error} />
      {(isNew || (c && tab === "config")) && <ConfigForm organizationId={orgId} connector={c ?? null} readOnly={!can("connector.manage")} />}
      {c && tab === "runs" && <RunsTab connectorId={c.id} />}
      {c && tab === "errors" && <ErrorsTab connectorId={c.id} />}
      {c && tab === "quarantine" && <QuarantineTab connectorId={c.id} />}
      {c && tab === "schema" && <SchemaTab connectorId={c.id} canManage={can("connector.manage")} />}
    </>
  );
}

function ConfigForm({ organizationId, connector, readOnly }: { organizationId: string; connector: Connector | null; readOnly: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const types = useQuery({ queryKey: ["connector-types"], queryFn: () => api.get<ConnectorType[]>("/api/v1/connector-types") });
  const [type, setType] = useState(connector?.type ?? "");
  const spec = types.data?.find((x) => x.type === type);
  const [form, setForm] = useState<FormState | null>(null);
  const [testRun, setTestRun] = useState<ConnectorRun | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  // One key per content, as for a note: sent again as it was, never stored twice; changed, it is another request.
  const keyRef = useRef({ key: newKey(), content: "" });

  useEffect(() => {
    if (!type && types.data?.length === 1) setType(types.data[0].type);
  }, [types.data, type]);
  // Changed meanwhile by someone else: the form takes the new values and keeps the ones being written.
  const from = useRef<{ type: string; form: FormState } | null>(null);
  useEffect(() => {
    if (!spec) return;
    const now = formOf(spec, connector, organizationId);
    const before = from.current?.type === spec.type ? from.current.form : null;
    from.current = { type: spec.type, form: now };
    setForm((f) => (f && before ? rebaseForm(f, before, now) : now));
  }, [spec?.type, connector?.version]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = useMutation({
    mutationFn: async () => {
      const body = { ...form!, settings: form!.settings };
      if (connector) return api.patch<Connector>(`/api/v1/connectors/${connector.id}`, { version: connector.version, ...body });
      const content = JSON.stringify({ type, ...body });
      if (keyRef.current.content !== content) keyRef.current = { key: newKey(), content };
      return api.create<Connector>("/api/v1/connectors", { type, ...body }, keyRef.current.key);
    },
    onSuccess: (saved) => {
      if (spec) { // saved: nothing is being written any more, the secrets least of all
        const now = formOf(spec, saved, organizationId);
        from.current = { type: spec.type, form: now };
        setForm(now);
      }
      void qc.invalidateQueries({ queryKey: ["connectors"] });
      qc.setQueryData(["connector", saved.id], saved);
      toast.success(t("common.saved"));
      if (!connector) navigate(`/organizations/${organizationId}/sources/${saved.id}`, { replace: true });
    },
    onError: readAgainOnConflict(qc, ["connector", connector?.id]),
  });
  const test = useMutation({
    mutationFn: () => api.post<ConnectorRun>(`/api/v1/connectors/${connector!.id}/test`),
    onSuccess: setTestRun,
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/v1/connectors/${connector!.id}`),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["connectors"] }); navigate(`/organizations/${organizationId}?tab=sources`, { replace: true }); },
  });

  if (!types.data) return <div className="muted">{t("common.loading")}</div>;
  const set = <K extends keyof FormState>(k: K, v: FormState[K]) => setForm((f) => (f ? { ...f, [k]: v } : f));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  return (
    <form className="panel" onSubmit={submit} style={{ maxWidth: 880 }}>
      <fieldset disabled={readOnly} style={{ border: 0, margin: 0, padding: 16, display: "flex", flexDirection: "column", gap: 22 }}>
        <ErrorAlert error={save.error ?? remove.error} where={(d) => typeof d.field === "string" && spec
          ? t(`connector_fields.${spec.type}.${d.field}`, { defaultValue: d.field }) : null} />
        <fieldset className="section">
          <legend>{t("connectors.general")}</legend>
          <div className="grid-2">
            <label className="field"><span>{t("connectors.type")}</span>
              <select className="input" value={type} disabled={!!connector} onChange={(e) => setType(e.target.value)} required>
                <option value="" disabled>{t("connectors.choose_type")}</option>
                {types.data.map((x) => <option key={x.type} value={x.type}>{t(`connector_types.${x.type}`, { defaultValue: x.type })}</option>)}
              </select></label>
            <label className="field"><span>{t("connectors.name")}</span>
              <input className="input mono" required maxLength={60} value={form?.name ?? ""} onChange={(e) => set("name", e.target.value)} />
              <span className="hint">{t("connectors.name_hint")}</span></label>
            <label className="check" style={{ alignSelf: "center" }}>
              <input type="checkbox" checked={form?.enabled ?? true} onChange={(e) => set("enabled", e.target.checked)} /> {t("connectors.enabled")}</label>
            {form?.enabled === false && <div className="field" style={{ alignSelf: "center" }}><span className="hint">{t("connectors.off_hint")}</span></div>}
          </div>
        </fieldset>

        {spec && form && (
          <fieldset className="section">
            <legend>{t("connectors.source_settings")}</legend>
            <p className="muted" style={{ margin: 0, fontSize: 12 }}>{t(`connector_types.${spec.type}_permissions`, { defaultValue: "" })}</p>
            <div className="grid-2">
              {spec.fields.map((f) => {
                const label = t(`connector_fields.${spec.type}.${f.name}`, { defaultValue: f.name });
                const isSet = connector?.secrets_set.includes(f.name);
                return (
                  <label key={f.name} className="field"><span>{label}</span>
                    {f.kind === "select" ? (
                      <select className="input" value={form.settings[f.name]} onChange={(e) => set("settings", { ...form.settings, [f.name]: e.target.value })}>
                        {f.options.map((o) => <option key={o} value={o}>{t(`connector_options.${spec.type}.${f.name}.${o}`, { defaultValue: o })}</option>)}
                      </select>
                    ) : f.kind === "secret" ? (
                      <SecretInput maxLength={f.max_length} required={f.required && !isSet} value={form.settings[f.name]}
                        hint={isSet ? connector?.secret_hints?.[f.name] ?? t("connectors.secret_set") : null}
                        onChange={(e) => set("settings", { ...form.settings, [f.name]: e.target.value })} />
                    ) : (
                      <input className="input mono" type="text" autoComplete="off" maxLength={f.max_length}
                        required={f.required} value={form.settings[f.name]}
                        onChange={(e) => set("settings", { ...form.settings, [f.name]: e.target.value })} />
                    )}
                    {f.kind === "secret" && <span className="hint">{isSet ? t("connectors.secret_keep") : t("connectors.secret_hint")}</span>}
                  </label>
                );
              })}
            </div>
          </fieldset>
        )}

        {spec && form && (
          <fieldset className="section">
            <legend>{t("connectors.ingestion")}</legend>
            <div className="grid-2">
              <label className="field"><span>{t("connectors.interval")}</span>
                <select className="input" value={form.poll_interval_s} onChange={(e) => set("poll_interval_s", Number(e.target.value))}>
                  {[30, 60, 120, 300, 600, 900].map((s) => <option key={s} value={s}>{t("connectors.every_seconds", { n: s })}</option>)}
                </select></label>
              <label className="field"><span>{t("connectors.min_severity")}</span>
                <select className="input" value={form.min_severity} onChange={(e) => set("min_severity", e.target.value as Severity)}>
                  {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
                </select></label>
              <label className="field"><span>{t("connectors.lookback")}</span>
                <IntInput className="input mono" min={0} max={720} value={form.initial_lookback_hours}
                  onChange={(n) => set("initial_lookback_hours", n)} />
                <span className="hint">{t("connectors.lookback_hint")}</span></label>
              <label className="check" style={{ alignSelf: "center" }}>
                <input type="checkbox" checked={form.import_closed} onChange={(e) => set("import_closed", e.target.checked)} /> {t("connectors.import_closed")}</label>
            </div>
          </fieldset>
        )}

        {spec && form && (
          <fieldset className="section">
            <legend>{t("connectors.severity_map")}</legend>
            <table className="tbl" style={{ border: "1px solid var(--border)", maxWidth: 480 }}>
              <thead><tr><th>{t("connectors.source_value")}</th><th>{t("connectors.nexum_value")}</th></tr></thead>
              <tbody>
                {spec.source_severities.map((s) => (
                  <tr key={s}>
                    <td className="mono">{s}</td>
                    <td><select className="input" aria-label={s} value={form.severity_map[s]} onChange={(e) => set("severity_map", { ...form.severity_map, [s]: e.target.value as Severity })}>
                      {SEVERITIES.map((x) => <option key={x} value={x}>{t(`severity.${x}`)}</option>)}
                    </select></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </fieldset>
        )}

        {testRun && (
          <div className={`alert ${testRun.status === "succeeded" ? "success" : "error"}`} role="status">
            <div>
              <div>{testRun.status === "succeeded" ? t("connectors.test_ok") : t(`errors.${testRun.error_code}`, { defaultValue: testRun.error_message ?? "" })}</div>
              <div className="code">{formatDateTime(testRun.finished_at)} · {testRun.http_calls} HTTP</div>
            </div>
          </div>
        )}
        {confirmDelete && <div className="alert error">{t("connectors.delete_warning")}</div>}
      </fieldset>
      {!readOnly && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, padding: "12px 16px", borderTop: "1px solid var(--border)" }}>
          {connector && (
            <button className="btn danger" type="button" onClick={() => (confirmDelete ? remove.mutate() : setConfirmDelete(true))}>
              {confirmDelete ? t("organizations.confirm_delete") : t("common.delete")}
            </button>
          )}
          {connector && <button className="btn" type="button" disabled={test.isPending} onClick={() => test.mutate()}>
            {test.isPending ? t("connectors.testing") : t("connectors.test")}</button>}
          <button className="btn primary" type="submit" style={{ marginLeft: "auto" }} disabled={save.isPending || !form}>{t("common.save")}</button>
        </div>
      )}
    </form>
  );
}
