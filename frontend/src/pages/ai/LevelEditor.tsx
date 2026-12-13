import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiLevelView, AiProvider, AiSection, AiTest, AiValues } from "../../api/types";
import { SEVERITIES } from "../../components/AlarmBits";
import { SecretInput } from "../../components/SecretInput";
import { ErrorAlert, useToast } from "../../components/Feedback";

type Draft = Partial<{ [K in AiSection]: AiValues[K] }>;

/** One level of the AI analysis settings (platform, tenant or organization). Each section is either inherited
 *  from the level above (read only) or customized here; the platform level has no level above. */
export function LevelEditor({ view, endpoint, onSaved, providers, testMentis }: {
  view: AiLevelView;
  endpoint: string;
  onSaved: (v: AiLevelView) => void;
  providers: AiProvider[];
  testMentis?: string;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const top = view.level === "platform";
  const [draft, setDraft] = useState<Draft>({});
  const [key, setKey] = useState("");
  useEffect(() => {
    setDraft(top ? { ...view.effective } : { ...view.own });
    setKey("");
  }, [view, top]);

  const save = useMutation({
    mutationFn: () => {
      const sections: Record<string, unknown> = {};
      for (const s of view.sections) {
        if (s in draft) sections[s] = draft[s];
        else if (s in view.own) sections[s] = null;
      }
      return api.patch<AiLevelView>(endpoint, { version: view.version, sections, mentis_key: key || null });
    },
    onSuccess: (v) => { onSaved(v); toast.success(t("common.saved")); },
  });

  const value = <K extends AiSection>(s: K): AiValues[K] => (draft[s] as AiValues[K] | undefined) ?? view.effective[s];
  const set = <K extends AiSection>(s: K, patch: Partial<AiValues[K]>) =>
    setDraft((d) => ({ ...d, [s]: { ...value(s), ...patch } }));
  const custom = (s: AiSection) => top || s in draft;
  const head = (s: AiSection) => top ? null : (
    custom(s)
      ? <>{t("ai.customized")}<button type="button" className="link-btn" onClick={() => setDraft((d) => { const n = { ...d }; delete n[s]; return n; })}>{t(view.level === "organization" ? "ai.restore_tenant" : "ai.restore_platform")}</button></>
      : <>{t(`ai.inherited_${view.source[s] === "default" ? "default" : view.source[s]}`)}<button type="button" className="link-btn" onClick={() => setDraft((d) => ({ ...d, [s]: { ...view.effective[s] } }))}>{t("ai.customize")}</button></>
  );
  const has = (s: AiSection) => view.sections.includes(s);
  const ro = (s: AiSection) => !custom(s);
  const providerName = (id: string | null) => providers.find((p) => p.id === id)?.name ?? (id ? t("ai.provider_unavailable") : "—");
  const enforced = view.enforced;

  return (
    <form onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }} style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <ErrorAlert error={save.error} />
      <div className="ai-grid">
        {has("provider") && (
          <Section title={t(view.level === "organization" ? "ai.provider_title_org" : "ai.provider_title")} head={head("provider")}>
            {ro("provider") ? (
              <dl className="props"><dt>{t("ai.provider")}</dt><dd>{providerName(value("provider").provider_id)}</dd></dl>
            ) : (
              <label className="field"><span>{t("ai.provider")}</span>
                <select className="input" value={value("provider").provider_id ?? ""}
                  onChange={(e) => set("provider", { provider_id: e.target.value || null })}>
                  <option value="">{t("ai.no_provider")}</option>
                  {providers.filter((p) => p.enabled).map((p) => (
                    <option key={p.id} value={p.id}>{p.name} · {p.model}{p.scope === "platform" && !top ? ` (${t("ai.platform_provider")})` : ""}</option>
                  ))}
                </select>
                <span className="hint">{t("ai.provider_hint")}</span>
              </label>
            )}
          </Section>
        )}
        {has("verdict_check") && (
          <Section title={t("ai.check_title")} head={head("verdict_check")}>
            <label className="field"><span>{t("ai.check_mode")}</span>
              <select className="input" disabled={ro("verdict_check")} value={value("verdict_check").mode}
                onChange={(e) => set("verdict_check", { mode: e.target.value as AiValues["verdict_check"]["mode"] })}>
                <option value="warn">{t("ai.check_mode_warn")}</option>
                <option value="block">{t("ai.check_mode_block")}</option>
                <option value="off">{t("ai.check_mode_off")}</option>
              </select>
              <span className="hint">{t("ai.check_hint")}<br /><b>{t("ai.check_mode_warn")}</b>: {t("ai.check_mode_warn_hint")}{" "}
                <b>{t("ai.check_mode_block")}</b>: {t("ai.check_mode_block_hint")}{" "}
                <b>{t("ai.check_mode_off")}</b>: {t("ai.check_mode_off_hint")}</span>
            </label>
            {value("verdict_check").mode !== "off" && (
              <label className="field"><span>{t("ai.check_model")}</span>
                <select className="input" disabled={ro("verdict_check")} value={value("verdict_check").provider_id ?? ""}
                  onChange={(e) => set("verdict_check", { provider_id: e.target.value || null })}>
                  <option value="">{t("ai.check_model_same")}</option>
                  {providers.filter((p) => p.enabled).map((p) => (
                    <option key={p.id} value={p.id}>{p.name} · {p.model}{p.scope === "platform" && !top ? ` (${t("ai.platform_provider")})` : ""}</option>
                  ))}
                </select>
                <span className="hint">{t("ai.check_model_hint")}</span>
              </label>
            )}
          </Section>
        )}
        {has("mentis") && (
          <Section title="Mentis" head={head("mentis")}>
            {ro("mentis") ? (
              <dl className="props"><dt>{t("ai.endpoint")}</dt><dd className="mono">{value("mentis").url ?? "—"}</dd>
                <dt>{t("ai.mentis_wait")}</dt><dd>{t("ai.minutes", { n: value("mentis").answer_minutes })}</dd>
                <dt>{t("ai.mentis_consultations")}</dt><dd>{value("mentis").max_consultations}</dd></dl>
            ) : (
              <>
                <label className="field"><span>{t("ai.endpoint")}</span>
                  <input className="input mono" type="url" placeholder="https://mentis.example.com" value={value("mentis").url ?? ""}
                    onChange={(e) => set("mentis", { url: e.target.value || null })} />
                  <span className="hint">{t("ai.mentis_url_hint")}</span>
                </label>
                <label className="field"><span>{t("ai.api_key")}</span>
                  <SecretInput value={key} hint={view.mentis_key_set ? view.mentis_key_hint ?? t("ai.key_kept") : null}
                    onChange={(e) => setKey(e.target.value)} />
                  <span className="hint">{t("ai.mentis_key_hint")}</span>
                </label>
                <label className="field"><span>{t("ai.mentis_wait")}</span>
                  <input className="input mono" type="number" min={1} max={15} value={value("mentis").answer_minutes}
                    onChange={(e) => set("mentis", { answer_minutes: Number(e.target.value) })} />
                  <span className="hint">{t("ai.mentis_wait_hint")}</span>
                </label>
                <label className="field"><span>{t("ai.mentis_consultations")}</span>
                  <input className="input mono" type="number" min={0} max={20} value={value("mentis").max_consultations}
                    onChange={(e) => set("mentis", { max_consultations: Number(e.target.value) })} />
                  <span className="hint">{t("ai.mentis_consultations_hint")}</span>
                </label>
                {testMentis && <TestButton endpoint={testMentis} body={{ url: value("mentis").url, key: key || null }} />}
              </>
            )}
          </Section>
        )}
        {has("knowledge_base") && (
          <Section title={t("ai.kb_title")} head={head("knowledge_base")}>
            <KnowledgeBase readOnly={ro("knowledge_base")} value={value("knowledge_base")} onChange={(v) => set("knowledge_base", v)} />
          </Section>
        )}
        {has("automatic") && (
          <Section title={t("ai.automatic_title")} head={head("automatic")}>
            <label className="check"><input type="checkbox" disabled={ro("automatic")} checked={value("automatic").enabled}
              onChange={(e) => set("automatic", { enabled: e.target.checked })} /> {t("ai.automatic_enabled")}</label>
            <label className="field"><span>{t("ai.min_severity")}</span>
              <select className="input" disabled={ro("automatic")} value={value("automatic").min_severity}
                onChange={(e) => set("automatic", { min_severity: e.target.value as AiValues["automatic"]["min_severity"] })}>
                {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
              </select>
              <span className="hint">{t("ai.min_severity_hint")}</span>
            </label>
          </Section>
        )}
        {has("data") && (
          <Section title={t("ai.data_title")} head={head("data")}>
            <Check label={t("ai.raw_logs")} hint={enforced.no_raw_logs && !top ? t("ai.forbidden_by_platform") : t("ai.raw_logs_hint")}
              disabled={ro("data") || (enforced.no_raw_logs && !top)} checked={value("data").raw_logs}
              onChange={(v) => set("data", { raw_logs: v })} />
            {view.level === "organization" && (
              <Check label={t("ai.exclude_llm")} hint={t("ai.exclude_llm_hint")} disabled={ro("data")}
                checked={value("data").exclude_llm} onChange={(v) => set("data", { exclude_llm: v })} />
            )}
          </Section>
        )}
        {has("limits") && (
          <Section title={t("ai.limits_title")} head={head("limits")}>
            <div className="grid-2">
              <label className="field"><span>{t("ai.analyses_per_hour")}</span>
                <input className="input mono" type="number" min={0} disabled={ro("limits")} value={value("limits").analyses_per_hour}
                  onChange={(e) => set("limits", { analyses_per_hour: Number(e.target.value) })} />
                {!top && <span className="hint">{t("ai.platform_max", { n: enforced.max_analyses_per_hour.toLocaleString() })}</span>}
              </label>
              <label className="field"><span>{t("ai.tokens_per_day")}</span>
                <input className="input mono" type="number" min={0} step={1} disabled={ro("limits")} value={value("limits").tokens_per_day}
                  onChange={(e) => set("limits", { tokens_per_day: Number(e.target.value) })} />
                {!top && <span className="hint">{t("ai.platform_max", { n: enforced.max_tokens_per_day.toLocaleString() })}</span>}
              </label>
            </div>
            <span className="muted" style={{ fontSize: 11 }}>{t("ai.audit_note")}</span>
          </Section>
        )}
        {has("queries") && (
          <Section title={t("ai.queries_title")} head={head("queries")}>
            <p className="muted" style={{ margin: 0, fontSize: 12 }}>{t("ai.queries_hint")}</p>
            <div className="grid-2">
              <label className="field"><span>{t("ai.max_window_hours")}</span>
                <input className="input mono" type="number" min={1} max={2160} step={1} disabled={ro("queries")} value={value("queries").max_window_hours}
                  onChange={(e) => set("queries", { max_window_hours: Number(e.target.value) })} /></label>
              <label className="field"><span>{t("ai.max_rows")}</span>
                <input className="input mono" type="number" min={1} max={50000} step={1} disabled={ro("queries")} value={value("queries").max_rows}
                  onChange={(e) => set("queries", { max_rows: Number(e.target.value) })} /></label>
              <label className="field"><span>{t("ai.max_queries")}</span>
                <input className="input mono" type="number" min={1} max={200} step={1} disabled={ro("queries")} value={value("queries").max_queries}
                  onChange={(e) => set("queries", { max_queries: Number(e.target.value) })} /></label>
            </div>
            <label className="field"><span>{t("ai.allowed_tables")}</span>
              <textarea className="input mono" rows={3} disabled={ro("queries")} value={value("queries").allowed_tables.join("\n")}
                onChange={(e) => set("queries", { allowed_tables: e.target.value.split("\n") })} />
              <span className="hint">{t("ai.allowed_tables_hint")}</span></label>
          </Section>
        )}
        {has("investigation") && (
          <Section title={t("ai.investigation_title")} head={head("investigation")}>
            <label className="field"><span>{t("ai.investigation_instructions")}</span>
              <textarea className="input" rows={5} maxLength={4000} disabled={ro("investigation")} value={value("investigation").instructions}
                placeholder={t("ai.investigation_placeholder")}
                onChange={(e) => set("investigation", { instructions: e.target.value })} />
              <span className="hint">{t("ai.investigation_hint")}</span></label>
          </Section>
        )}
        {has("correlation") && (
          <Section title={t("ai.correlation_title")} head={head("correlation")}>
            <Check label={t("ai.correlation_enabled")} checked={value("correlation").enabled} disabled={ro("correlation")}
              onChange={(v) => set("correlation", { enabled: v })} />
            <div className="grid-2">
              <label className="field"><span>{t("ai.correlation_window")}</span>
                <input className="input mono" type="number" min={1} max={168} disabled={ro("correlation") || !value("correlation").enabled}
                  value={value("correlation").window_hours} onChange={(e) => set("correlation", { window_hours: Number(e.target.value) })} /></label>
            </div>
            <Check label={t("ai.correlation_chains")} hint={t("ai.correlation_chains_hint")} checked={value("correlation").chains}
              disabled={ro("correlation") || !value("correlation").enabled} onChange={(v) => set("correlation", { chains: v })} />
            <Check label={t("ai.correlation_apply")} hint={t("ai.correlation_apply_hint")} checked={value("correlation").apply_verdict_to_case}
              disabled={ro("correlation")} onChange={(v) => set("correlation", { apply_verdict_to_case: v })} />
          </Section>
        )}
        {has("tuning") && (
          <Section title={t("ai.tuning_title")} head={head("tuning")}>
            <Check label={t("ai.tuning_enabled")} checked={value("tuning").enabled} disabled={ro("tuning")}
              onChange={(v) => set("tuning", { enabled: v })} />
            <div className="grid-2">
              <label className="field"><span>{t("ai.tuning_min")}</span>
                <input className="input mono" type="number" min={2} max={100} disabled={ro("tuning") || !value("tuning").enabled}
                  value={value("tuning").min_false_positives} onChange={(e) => set("tuning", { min_false_positives: Number(e.target.value) })} /></label>
              <label className="field"><span>{t("ai.tuning_days")}</span>
                <input className="input mono" type="number" min={1} max={180} disabled={ro("tuning") || !value("tuning").enabled}
                  value={value("tuning").window_days} onChange={(e) => set("tuning", { window_days: Number(e.target.value) })} /></label>
            </div>
            <p className="muted" style={{ margin: 0, fontSize: 12 }}>{t("ai.tuning_hint")}</p>
          </Section>
        )}
        {has("approval") && (
          <Section title={t("ai.approval_title")} head={head("approval")}>
            <div className="grid-2">
              <label className="field"><span>{t("ai.approval_updates")}</span>
                <select className="input" disabled={ro("approval")} value={value("approval").source_updates}
                  onChange={(e) => set("approval", { source_updates: e.target.value as AiValues["approval"]["source_updates"] })}>
                  {(["approval", "automatic", "never"] as const).map((x) => <option key={x} value={x}>{t(`ai.approval_updates_${x}`)}</option>)}
                </select></label>
              <label className="field"><span>{t("ai.approval_threshold")}</span>
                <input className="input mono" type="number" min={50} max={100} disabled={ro("approval") || value("approval").source_updates !== "automatic"}
                  value={value("approval").auto_min_confidence}
                  onChange={(e) => set("approval", { auto_min_confidence: Number(e.target.value) })} /></label>
              <label className="field"><span>{t("ai.approval_queries")}</span>
                <select className="input" disabled={ro("approval")} value={value("approval").queries}
                  onChange={(e) => set("approval", { queries: e.target.value as AiValues["approval"]["queries"] })}>
                  {(["within_limits", "approval"] as const).map((x) => <option key={x} value={x}>{t(`ai.approval_queries_${x}`)}</option>)}
                </select></label>
              <label className="field"><span>{t("ai.approval_closure")}</span>
                <input className="input" disabled value={t("ai.approval_closure_value")} /></label>
            </div>
            <p className="muted" style={{ margin: 0, fontSize: 12 }}>{t("ai.approval_hint")}</p>
          </Section>
        )}
        {has("playbooks") && (
          <Section title={t("ai.playbooks_title")} head={head("playbooks")}>
            <Check label={t("ai.playbooks_enabled")} hint={t("ai.playbooks_hint")} checked={value("playbooks").enabled}
              disabled={ro("playbooks")} onChange={(v) => set("playbooks", { enabled: v })} />
          </Section>
        )}
        {has("enforced") && (
          <Section title={t("ai.enforced_title")} head={null}>
            <p className="muted" style={{ margin: 0, fontSize: 12 }}>{t("ai.enforced_hint")}</p>
            <Check label={t("ai.forbid_raw_logs")} checked={value("enforced").no_raw_logs} onChange={(v) => set("enforced", { no_raw_logs: v })} />
            <div className="grid-2">
              <label className="field"><span>{t("ai.max_analyses_per_hour")}</span>
                <input className="input mono" type="number" min={0} value={value("enforced").max_analyses_per_hour}
                  onChange={(e) => set("enforced", { max_analyses_per_hour: Number(e.target.value) })} /></label>
              <label className="field"><span>{t("ai.max_tokens_per_day")}</span>
                <input className="input mono" type="number" min={0} step={1} value={value("enforced").max_tokens_per_day}
                  onChange={(e) => set("enforced", { max_tokens_per_day: Number(e.target.value) })} /></label>
            </div>
          </Section>
        )}
      </div>
      <div style={{ display: "flex", justifyContent: "flex-end" }}>
        <button className="btn primary" type="submit" disabled={save.isPending}>{t("common.save")}</button>
      </div>
    </form>
  );
}

function Section({ title, head, children }: { title: string; head: ReactNode; children: ReactNode }) {
  return (
    <section className="panel">
      <div className="panel-head">{title}{head && <span className="ph-right">{head}</span>}</div>
      <div className="panel-body stack">{children}</div>
    </section>
  );
}

function Check({ label, hint, checked, disabled, onChange }: {
  label: string; hint?: string; checked: boolean; disabled?: boolean; onChange: (v: boolean) => void;
}) {
  return (
    <div>
      <label className="check"><input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /> {label}</label>
      {hint && <div className="muted check-hint">{hint}</div>}
    </div>
  );
}

function KnowledgeBase({ readOnly, value, onChange }: {
  readOnly: boolean; value: AiValues["knowledge_base"]; onChange: (v: AiValues["knowledge_base"]) => void;
}) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["mentis-customers"], queryFn: () => api.get<{ id: string; name: string }[]>("/api/v1/ai/mentis/customers"),
    enabled: !readOnly, retry: false });
  if (readOnly) return <dl className="props"><dt>{t("ai.kb")}</dt><dd>{value.name ?? "—"}</dd></dl>;
  return (
    <label className="field"><span>{t("ai.kb")}</span>
      <select className="input" value={value.customer_id ?? ""} disabled={!q.data}
        onChange={(e) => onChange({ customer_id: e.target.value || null, name: q.data?.find((c) => c.id === e.target.value)?.name ?? null })}>
        <option value="">{t("ai.kb_none")}</option>
        {value.customer_id && !q.data?.some((c) => c.id === value.customer_id) && <option value={value.customer_id}>{value.name ?? value.customer_id}</option>}
        {q.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select>
      <span className="hint">{q.error ? t("ai.kb_unavailable") : t("ai.kb_hint")}</span>
    </label>
  );
}

export function TestButton({ endpoint, body }: { endpoint: string; body?: unknown }) {
  const { t } = useTranslation();
  const test = useMutation({ mutationFn: () => api.post<AiTest>(endpoint, body ?? {}) });
  const r = test.data;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
      <button type="button" className="btn" disabled={test.isPending} onClick={() => test.mutate()}>{t("ai.test")}</button>
      {test.isPending && <span className="muted">{t("ai.testing")}</span>}
      {r && (
        <span className="sev">
          <span className={`dot ${r.ok ? "healthy" : "failing"}`} aria-hidden="true" />
          {r.ok ? t("ai.test_ok", { s: ((r.duration_ms ?? 0) / 1000).toFixed(1) })
            : t(`errors.${r.error_code}`, { defaultValue: r.message ?? r.error_code ?? "" })}
        </span>
      )}
      {r && !r.ok && r.message && <div className="hint mono test-detail">{providerMessage(r.message)}</div>}
      <ErrorAlert error={test.error} />
    </div>
  );
}

/** The provider's own words from an error ("HTTP 400: {json}"), for the analyst to act on (billing, quota, model). */
function providerMessage(message: string): string {
  const json = message.indexOf("{");
  if (json < 0) return message;
  try {
    const body = JSON.parse(message.slice(json));
    return `${message.slice(0, json).trim()} ${body?.error?.message ?? body?.message ?? ""}`.trim();
  } catch {
    return message;
  }
}
