import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { ProviderKind, ProviderModels } from "../../api/types";
import { Icon } from "../../components/Icon";

/** What the provider is asked for its models: the fields as last committed in the form (not every keystroke). */
export interface ModelProbe {
  kind: ProviderKind;
  endpoint: string;
  api_version: string;
  api_key: string;
  provider_id: string | null; // its stored key is used when no key is typed
}

/** The model field of a provider: the models the key can call, read from the provider (Azure: its deployments).
 *  Falls back to a text field when the provider does not list them. */
export function ModelPicker({ base, probe, ready, value, onChange }: {
  base: string; probe: ModelProbe; ready: boolean; value: string; onChange: (id: string, label: string) => void;
}) {
  const { t } = useTranslation();
  const list = useQuery({
    queryKey: ["provider-models", base, probe],
    queryFn: () => api.post<ProviderModels>(`${base}/models`, { ...probe, endpoint: probe.endpoint || null,
      api_version: probe.api_version || null, api_key: probe.api_key || null }),
    enabled: ready,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const label = probe.kind === "azure_openai" ? t("ai.deployment") : t("ai.model");
  const r = list.data;
  const models = r?.ok ? r.models : [];
  const reload = ready && (
    <button type="button" className="icon-btn" title={t("ai.models_reload")} aria-label={t("ai.models_reload")}
      disabled={list.isFetching} onClick={() => void list.refetch()}><Icon name="refresh" size={16} /></button>
  );

  if (r && (!r.ok || models.length === 0)) {
    return (
      <label className="field"><span>{label}</span>
        <div className="field-row">
          <input className="input mono" required value={value} onChange={(e) => onChange(e.target.value, e.target.value)} />
          {reload}
        </div>
        <span className="hint">{r.ok ? t("ai.models_none")
          : t(`errors.${r.error_code}`, { defaultValue: r.message ?? r.error_code ?? "" })} · {t("ai.models_manual")}</span>
      </label>
    );
  }
  const known = models.some((m) => m.id === value);
  return (
    <label className="field"><span>{label}</span>
      <div className="field-row">
        <select className="input mono" required disabled={!r} value={value}
          onChange={(e) => onChange(e.target.value, models.find((m) => m.id === e.target.value)?.label ?? e.target.value)}>
          {!r && <option value={value}>{ready ? t("ai.models_loading") : t("ai.models_need_key")}</option>}
          {r && <option value="" disabled>{t("ai.model_pick", { n: models.length })}</option>}
          {r && value && !known && <option value={value}>{t("ai.model_unavailable", { id: value })}</option>}
          {models.map((m) => <option key={m.id} value={m.id}>{m.label === m.id ? m.id : `${m.label} · ${m.id}`}</option>)}
        </select>
        {reload}
      </div>
    </label>
  );
}
