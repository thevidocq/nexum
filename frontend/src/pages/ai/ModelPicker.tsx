import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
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

const OTHER = "__other__";

/** The model field of a provider: the models the key can call, read from the provider (Azure: its deployments).
 *  A text field when the provider does not list them, or for a model that its list leaves out (a preview). */
export function ModelPicker({ base, probe, ready, value, onChange, onType }: {
  base: string; probe: ModelProbe; ready: boolean; value: string;
  /** A model chosen: from the list, or typed, once the field is left. */
  onChange: (id: string, label: string, contextWindow: number | null) => void;
  /** While it is typed: the value only. */
  onType: (id: string) => void;
}) {
  const { t } = useTranslation();
  const [typed, setTyped] = useState(false);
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

  if (typed && models.length > 0) {
    return (
      <label className="field"><span>{label}</span>
        <div className="field-row">
          <input className="input mono" required autoFocus value={value} onChange={(e) => onType(e.target.value)}
            onBlur={(e) => { if (e.target.value) onChange(e.target.value, "", null); }} />
          <button type="button" className="icon-btn" title={t("ai.models_back")} aria-label={t("ai.models_back")}
            onClick={() => { setTyped(false); onChange("", "", null); }}><Icon name="x" size={16} /></button>
        </div>
        <span className="hint">{t("ai.models_typed_hint")}</span>
      </label>
    );
  }
  if (r && (!r.ok || models.length === 0)) {
    return (
      <label className="field"><span>{label}</span>
        <div className="field-row">
          <input className="input mono" required value={value} onChange={(e) => onType(e.target.value)}
            onBlur={(e) => { if (e.target.value) onChange(e.target.value, e.target.value, null); }} />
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
          onChange={(e) => {
            if (e.target.value === OTHER) { setTyped(true); onChange("", "", null); return; }
            const m = models.find((x) => x.id === e.target.value);
            onChange(e.target.value, m?.label ?? e.target.value, m?.context_window ?? null);
          }}>
          {!r && <option value={value}>{ready ? t("ai.models_loading") : t("ai.models_need_key")}</option>}
          {r && <option value="" disabled>{t("ai.model_pick", { n: models.length })}</option>}
          {r && value && !known && <option value={value}>{t("ai.model_unavailable", { id: value })}</option>}
          {models.map((m) => <option key={m.id} value={m.id}>{m.label === m.id ? m.id : `${m.label} · ${m.id}`}</option>)}
          {r && <option value={OTHER}>{t("ai.models_other")}</option>}
        </select>
        {reload}
      </div>
    </label>
  );
}
