import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiProvider, ModelLimits, ProviderKind, ProviderKindInfo, Reasoning } from "../../api/types";
import { readAgainOnConflict } from "../../components/conflict";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Modal } from "../../components/Modal";
import { SecretInput } from "../../components/SecretInput";
import { formatNumber } from "../../i18n";
import { IntInput } from "./IntInput";
import { TestButton } from "./LevelEditor";
import { ModelPicker, type ModelProbe } from "./ModelPicker";
import { automaticReplyLimit, highestReplyLimit } from "./replyLimit";

const KINDS: ProviderKind[] = ["anthropic", "openai", "mistral", "azure_openai", "openai_compatible"];

/** Language model providers of one level: the tenant's own (plus the platform's shared ones, read only),
 *  or the platform's. A row opens the provider; keys are write-only. */
export function ProvidersPanel({ base, own, shared, queryKey }: {
  base: string; own: AiProvider[]; shared: AiProvider[]; queryKey: unknown[];
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState<AiProvider | "new" | null>(null);
  const platform = base.startsWith("/api/v1/platform");
  return (
    <section className="panel">
      <div className="panel-head">{t("ai.providers_title")}
        <span className="ph-right"><button type="button" className="link-btn" onClick={() => setOpen("new")}>
          <Icon name="plus" size={14} /> {t("ai.add_provider")}</button></span>
      </div>
      <div className="table-wrap">
        <table className="tbl" style={{ minWidth: 620 }}>
          <thead><tr><th>{t("ai.name")}</th><th>{t("ai.kind")}</th><th>{t("ai.model")}</th>
            <th>{t("common.status")}</th>{platform && <th>{t("ai.shared")}</th>}</tr></thead>
          <tbody>
            {own.map((p) => (
              <tr key={p.id} className="clickable" onClick={() => setOpen(p)}>
                <td style={{ fontWeight: 500 }}><button type="button" className="cell-link" onClick={(e) => { e.stopPropagation(); setOpen(p); }}>{p.name}</button></td>
                <td className="muted">{t(`ai.kind_${p.kind}`)}</td>
                <td className="mono">{p.model}</td>
                <td>{p.enabled ? t("common.active") : t("common.inactive")}</td>
                {platform && <td>{p.shared ? t("ai.shared_yes") : "—"}</td>}
              </tr>
            ))}
            {shared.map((p) => (
              <tr key={p.id}>
                <td style={{ fontWeight: 500 }}>{p.name}</td>
                <td className="muted">{t(`ai.kind_${p.kind}`)} · {t("ai.platform_provider")}</td>
                <td className="mono">{p.model}</td>
                <td>{t("common.active")}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {own.length + shared.length === 0 && <div className="empty">{t("ai.no_providers")}</div>}
      </div>
      {open && <ProviderForm base={base} provider={open === "new" ? null : open} platform={platform} queryKey={queryKey}
        onClose={() => setOpen(null)} />}
    </section>
  );
}

type ContextSource = "provider" | "ollama" | "ollama_max" | "unknown" | "manual";

function ProviderForm({ base, provider, platform, queryKey, onClose }: {
  base: string; provider: AiProvider | null; platform: boolean; queryKey: unknown[]; onClose: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useState({
    name: provider?.name ?? "", kind: provider?.kind ?? "anthropic" as ProviderKind, model: provider?.model ?? "",
    endpoint: provider?.endpoint ?? "", api_version: provider?.api_version ?? "", context_window: provider?.context_window ?? 128000,
    max_reply_tokens: provider?.max_reply_tokens?.toString() ?? "", reasoning: provider?.reasoning ?? "default" as Reasoning,
    api_key: "", shared: provider?.shared ?? false, enabled: provider?.enabled ?? true,
  });
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));
  const done = () => { void qc.invalidateQueries({ queryKey }); toast.success(t("common.saved")); onClose(); };
  const save = useMutation({
    mutationFn: async () => {
      // Saved while the window of the model just typed is being read, or before: with its own, never with that of the model before.
      const read = await (reading.current ?? (f.model !== known.current ? readWindow(f.model) : null));
      const body = { ...f, context_window: read ?? f.context_window, endpoint: f.endpoint || null, api_version: f.api_version || null, api_key: f.api_key || null,
        max_reply_tokens: f.max_reply_tokens ? Number(f.max_reply_tokens) : null };
      return provider ? api.patch(`${base}/${provider.id}`, { ...body, version: provider.version }) : api.post(base, body);
    },
    onSuccess: done,
    onError: readAgainOnConflict(qc, queryKey),
  });
  const remove = useMutation({ mutationFn: () => api.del(`${base}/${provider!.id}`), onSuccess: done });
  const [confirmDelete, setConfirmDelete] = useState(false);
  const needsEndpoint = f.kind === "azure_openai" || f.kind === "openai_compatible";
  const kinds = useQuery({
    queryKey: ["provider-kinds", base],
    queryFn: () => api.get<ProviderKindInfo[]>(base.replace(/\/providers$/, "/provider-kinds")),
    staleTime: Infinity,
  });
  const defaultEndpoint = (k: ProviderKind) => kinds.data?.find((x) => x.kind === k)?.default_endpoint ?? "";
  // The endpoint field shows the provider's default address, editable; a new kind replaces an untouched default.
  useEffect(() => {
    if (kinds.data && !f.endpoint) set({ endpoint: defaultEndpoint(f.kind) });
  }, [kinds.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const chooseKind = (k: ProviderKind) => {
    stopReading();
    known.current = "";
    set({ kind: k, model: "", endpoint: !f.endpoint || f.endpoint === defaultEndpoint(f.kind) ? defaultEndpoint(k) : f.endpoint });
  };
  // The models are read again only when a field is committed (blur, change of kind), not on every keystroke.
  const commit = (): ModelProbe => ({ kind: f.kind, endpoint: f.endpoint, api_version: f.api_version, api_key: f.api_key,
    provider_id: provider?.id ?? null });
  const [probe, setProbe] = useState<ModelProbe>(commit);
  useEffect(() => setProbe(commit()), [f.kind]); // eslint-disable-line react-hooks/exhaustive-deps
  const recommit = () => setProbe(commit());
  // The context window: read from the provider when the model is chosen (as in Mentis), typed when it does not say.
  const [ctxSource, setCtxSource] = useState<ContextSource | null>(null);
  // The model whose window is known (read, being read, or typed by hand): leaving its field again asks nothing.
  const known = useRef(provider?.model ?? "");
  const reading = useRef<Promise<number | null> | null>(null);
  const stopReading = () => { reading.current = null; }; // a late answer changes nothing
  const readWindow = (model: string): Promise<number | null> => {
    known.current = model;
    setCtxSource(null);
    const mine: Promise<number | null> = api.post<ModelLimits>(`${base}/model-limits`, { ...probe, endpoint: probe.endpoint || null,
      api_version: probe.api_version || null, api_key: probe.api_key || null, model })
      .catch(() => null)
      .then((r) => {
        if (reading.current !== mine) return null;
        reading.current = null;
        if (r?.context_window) set({ context_window: r.context_window });
        setCtxSource(r?.context_window ? r.source ?? "provider" : "unknown");
        return r?.context_window ?? null;
      });
    reading.current = mine;
    return mine;
  };
  const chooseModel = (model: string, label: string, listed: number | null) => {
    setF((x) => ({ ...x, model, name: x.name || label }));
    if (listed) { known.current = model; stopReading(); set({ context_window: listed }); setCtxSource("provider"); }
    else if (model && model !== known.current) void readWindow(model);
  };
  const ready = !!probe.endpoint && (!!probe.api_key || !!provider?.key_set || probe.kind === "openai_compatible");

  return (
    <Modal title={provider ? provider.name : t("ai.add_provider")} onClose={onClose}
      footer={
        <>
          {provider && (
            <button className="btn danger" type="button" style={{ marginRight: "auto" }} disabled={remove.isPending}
              onClick={() => (confirmDelete ? remove.mutate() : setConfirmDelete(true))}>
              {confirmDelete ? t("ai.confirm_delete") : t("common.delete")}
            </button>
          )}
          <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn primary" type="submit" form="provider-form" disabled={save.isPending}>{t("common.save")}</button>
        </>
      }>
      <form id="provider-form" style={{ display: "flex", flexDirection: "column", gap: 14 }} onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }}>
        <ErrorAlert error={save.error ?? remove.error} />
        <label className="field"><span>{t("ai.name")}</span>
          <input className="input" required maxLength={80} value={f.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <label className="field"><span>{t("ai.kind")}</span>
          <select className="input" disabled={!!provider} value={f.kind} onChange={(e) => chooseKind(e.target.value as ProviderKind)}>
            {KINDS.map((k) => <option key={k} value={k}>{t(`ai.kind_${k}`)}</option>)}
          </select>
          <span className="hint">{t(`ai.kind_${f.kind}_hint`)}</span></label>
        <label className="field"><span>{t("ai.endpoint")}</span>
          <input className="input mono" type="url" required={needsEndpoint} value={f.endpoint} onBlur={recommit}
            onChange={(e) => set({ endpoint: e.target.value })}
            placeholder={f.kind === "azure_openai" ? "https://<resource>.openai.azure.com" : "http://vllm.internal:8000/v1"} /></label>
        {f.kind === "azure_openai" && (
          <label className="field"><span>{t("ai.api_version")}</span>
            <input className="input mono" value={f.api_version} placeholder="2024-10-21" onBlur={recommit}
              onChange={(e) => set({ api_version: e.target.value })} /></label>
        )}
        <label className="field"><span>{t("ai.api_key")}</span>
          <SecretInput value={f.api_key} required={!provider && f.kind !== "openai_compatible"} onBlur={recommit}
            hint={provider?.key_set ? provider.key_hint ?? t("ai.key_kept") : null} onChange={(e) => set({ api_key: e.target.value })} />
          <span className="hint">{t("ai.key_hint")}</span></label>
        <ModelPicker base={base} probe={probe} ready={ready} value={f.model}
          onChange={chooseModel} onType={(model) => { stopReading(); if (known.current !== model) known.current = ""; set({ model }); }} />
        <label className="field"><span>{t("ai.context_window")}</span>
          <IntInput className="input mono" min={1000} max={10_000_000} value={f.context_window} style={{ maxWidth: 220 }}
            onChange={(n) => { stopReading(); known.current = f.model; set({ context_window: n }); setCtxSource("manual"); }} />
          {ctxSource && ctxSource !== "ollama_max" && <span className="hint">{{ provider: t("ai.context_provider"),
            ollama: t("ai.context_ollama"), unknown: t("ai.context_unknown"), manual: t("ai.context_manual") }[ctxSource]}</span>}
        </label>
        {ctxSource === "ollama_max" && (
          <div className="ctx-warn inv-ctx" role="note"><Icon name="alert-triangle" size={14} /><div><p>{t("ai.context_ollama_max")}</p></div></div>
        )}
        <label className="field"><span>{t("ai.max_reply_tokens")}</span>
          <input className="input mono" type="number" step={1} min={1000} max={highestReplyLimit(f.context_window)} style={{ maxWidth: 220 }}
            value={f.max_reply_tokens} placeholder={formatNumber(automaticReplyLimit(f.context_window))}
            onChange={(e) => set({ max_reply_tokens: e.target.value })} />
          <span className="hint">{f.max_reply_tokens ? t("ai.max_reply_manual")
            : t("ai.max_reply_automatic", { n: formatNumber(automaticReplyLimit(f.context_window)) })} {t("ai.max_reply_hint")}</span>
        </label>
        <label className="field"><span>{t("ai.reasoning")}</span>
          <select className="input" style={{ maxWidth: 260 }} value={f.reasoning}
            onChange={(e) => set({ reasoning: e.target.value as Reasoning })}>
            <option value="default">{t("ai.reasoning_default")}</option>
            <option value="off">{t("ai.reasoning_off")}</option>
            <option value="low">{t("ai.reasoning_low")}</option>
            <option value="medium">{t("ai.reasoning_medium")}</option>
            <option value="high">{t("ai.reasoning_high")}</option>
          </select>
          <span className="hint">{t("ai.reasoning_hint")}</span>
        </label>
        {platform && <label className="check"><input type="checkbox" checked={f.shared} onChange={(e) => set({ shared: e.target.checked })} /> {t("ai.shared_label")}</label>}
        <label className="check"><input type="checkbox" checked={f.enabled} onChange={(e) => set({ enabled: e.target.checked })} /> {t("ai.enabled")}</label>
        {provider && <TestButton endpoint={`${base}/${provider.id}/test`} />}
      </form>
    </Modal>
  );
}

/** Providers of the tenant (own + shared by the platform), for the tenant's settings and organization pages. */
export function useTenantProviders(enabled = true) {
  return useQuery({
    queryKey: ["ai-providers"],
    queryFn: () => api.get<{ own: AiProvider[]; shared: AiProvider[] }>("/api/v1/ai/providers"),
    enabled,
  });
}
