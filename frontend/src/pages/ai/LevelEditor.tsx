import { useMutation, useQuery } from "@tanstack/react-query";
import { Fragment, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import { formatNumber } from "../../i18n";
import type { AiLevelView, AiProvider, AiSection, AiTest, AiValues } from "../../api/types";
import { SEVERITIES } from "../../components/AlarmBits";
import { SecretInput } from "../../components/SecretInput";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { CorrelationSettings } from "./CorrelationSettings";
import { Row, SaveBar, SetSection, Toggle } from "./SettingsLayout";
import { IntInput } from "./IntInput";
import { PromptsPanel } from "./prompts/PromptsPanel";
import { settingWhere } from "./settingsLabels";

type Draft = Partial<{ [K in AiSection]: AiValues[K] }>;

/** Sections by group, in the order of the page (and of its index). */
const GROUPS: { id: string; sections: AiSection[] }[] = [
  { id: "model", sections: ["provider", "verdict_check"] },
  { id: "knowledge", sections: ["mentis", "knowledge_base"] },
  { id: "automation", sections: ["automatic", "approval", "playbooks"] },
  { id: "investigation", sections: ["investigation", "queries", "data"] },
  { id: "prompts", sections: [] },
  { id: "correlation", sections: ["correlation"] },
  { id: "tuning", sections: ["tuning"] },
  { id: "limits", sections: ["limits", "enforced"] },
];

/** One level of the AI analysis settings (platform, tenant or organization). Each section is either inherited
 *  from the level above (read only) or customized here; the platform level has no level above. `models`: the
 *  models panel, shown first in the Model group (tenant and platform). */
export function LevelEditor({ view, endpoint, onSaved, providers, testMentis, models, prompts }: {
  view: AiLevelView;
  endpoint: string;
  onSaved: (v: AiLevelView) => void;
  providers: AiProvider[];
  testMentis?: string;
  models?: ReactNode;
  /** The prompts of this level (its API), a group of its own with its own saving; none for an organization. */
  prompts?: string;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const top = view.level === "platform";
  const base = useMemo<Draft>(() => (top ? { ...view.effective } : { ...view.own }), [view, top]);
  const [draft, setDraft] = useState<Draft>(base);
  const [key, setKey] = useState("");
  useEffect(() => { setDraft(base); setKey(""); }, [base]);

  const save = useMutation({
    mutationFn: () => {
      // Only what changed: a section customized or edited (its value), or restored (null). An unchanged section is
      // not sent, so a value stored earlier that is no longer valid (a model since removed) never blocks a save.
      const sections: Record<string, unknown> = {};
      for (const s of changedSections) sections[s] = s in draft ? draft[s] : null;
      return api.patch<AiLevelView>(endpoint, { version: view.version, sections, mentis_key: mentisKey || null });
    },
    onSuccess: (v) => { onSaved(v); toast.success(t("common.saved")); },
  });
  const changedSections = view.sections.filter((s) => JSON.stringify(draft[s] ?? null) !== JSON.stringify(base[s] ?? null));
  const mentisKey = top || "mentis" in draft ? key : "";  // a key typed before Mentis was restored is not sent
  const changed = changedSections.length + (mentisKey ? 1 : 0);

  // Not customized here: the value inherited from the level above (also right after "Restore", before saving).
  const value = <K extends AiSection>(s: K): AiValues[K] =>
    (draft[s] as AiValues[K] | undefined) ?? (top ? view.effective[s] : view.inherited[s]);
  const set = <K extends AiSection>(s: K, patch: Partial<AiValues[K]>) =>
    setDraft((d) => ({ ...d, [s]: { ...value(s), ...patch } }));
  const custom = (s: AiSection) => top || s in draft;
  const status = (s: AiSection) => top ? null : (
    custom(s)
      ? <><span>{t("ai.customized")}</span><button type="button" className="link-btn" onClick={() => {
          setDraft((d) => { const n = { ...d }; delete n[s]; return n; });
          if (s === "mentis") setKey("");
        }}>{t(view.level === "organization" ? "ai.restore_tenant" : "ai.restore_platform")}</button></>
      : <><span>{t(`ai.inherited_${view.inherited_source[s] === "default" ? "default" : view.inherited_source[s]}`)}</span><button type="button" className="link-btn" onClick={() => setDraft((d) => ({ ...d, [s]: { ...value(s) } }))}>{t("ai.customize")}</button></>
  );
  const has = (s: AiSection) => view.sections.includes(s);
  const ro = (s: AiSection) => !custom(s);
  const enforced = view.enforced;
  // A stored model that is disabled (by name) or gone is shown as such (never as "No model").
  const unavailable = (id: string | null) => {
    const stored = providers.find((p) => p.id === id);
    if (!id || stored?.enabled) return null;
    return <option value={id}>{stored ? t("ai.provider_inactive", { name: stored.name, model: stored.model }) : t("ai.provider_unavailable")}</option>;
  };
  const modelOptions = providers.filter((p) => p.enabled).map((p) => (
    <option key={p.id} value={p.id}>{p.name} · {p.model}{p.scope === "platform" && !top ? ` (${t("ai.platform_provider")})` : ""}</option>
  ));

  const sections: Record<AiSection, () => ReactNode> = {
    provider: () => (
      <SetSection id="provider" title={t(view.level === "organization" ? "ai.provider_title_org" : "ai.provider_title")} status={status("provider")}>
        <Row label={t("ai.provider")} hint={t("ai.provider_hint")}>
          <select className="input" disabled={ro("provider")} value={value("provider").provider_id ?? ""}
            onChange={(e) => set("provider", { provider_id: e.target.value || null })}>
            <option value="">{t("ai.no_provider")}</option>
            {unavailable(value("provider").provider_id)}
            {modelOptions}
          </select>
        </Row>
      </SetSection>
    ),
    verdict_check: () => (
      <SetSection id="verdict_check" title={t("ai.check_title")} status={status("verdict_check")} intro={t("ai.check_hint")}>
        <Row label={t("ai.check_mode")} hint={<><b>{t("ai.check_mode_warn")}</b>: {t("ai.check_mode_warn_hint")}{" "}
          <b>{t("ai.check_mode_block")}</b>: {t("ai.check_mode_block_hint")}{" "}
          <b>{t("ai.check_mode_off")}</b>: {t("ai.check_mode_off_hint")}</>}>
          <select className="input" disabled={ro("verdict_check")} value={value("verdict_check").mode}
            onChange={(e) => set("verdict_check", { mode: e.target.value as AiValues["verdict_check"]["mode"] })}>
            <option value="warn">{t("ai.check_mode_warn")}</option>
            <option value="block">{t("ai.check_mode_block")}</option>
            <option value="off">{t("ai.check_mode_off")}</option>
          </select>
        </Row>
        <Row label={t("ai.check_correct")} hint={t("ai.check_correct_hint")}>
          <Toggle label={t("common.enabled")} disabled={ro("verdict_check") || value("verdict_check").mode !== "warn"}
            checked={value("verdict_check").mode === "block" || (value("verdict_check").mode === "warn" && value("verdict_check").correct)}
            onChange={(v) => set("verdict_check", { correct: v })} />
        </Row>
        <Row label={t("ai.check_model")} hint={t("ai.check_model_hint")}>
          <select className="input" disabled={ro("verdict_check") || value("verdict_check").mode === "off"}
            value={value("verdict_check").provider_id ?? ""}
            onChange={(e) => set("verdict_check", { provider_id: e.target.value || null })}>
            <option value="">{t("ai.check_model_same")}</option>
            {unavailable(value("verdict_check").provider_id)}
            {modelOptions}
          </select>
        </Row>
      </SetSection>
    ),
    mentis: () => (
      <SetSection id="mentis" title="Mentis" status={status("mentis")}>
        <Row label={t("ai.endpoint")} hint={t("ai.mentis_url_hint")}>
          <input className="input mono" type="url" placeholder="https://mentis.example.com" disabled={ro("mentis")}
            value={value("mentis").url ?? ""} onChange={(e) => set("mentis", { url: e.target.value || null })} />
        </Row>
        {!ro("mentis") && (
          <Row label={t("ai.api_key")} hint={t("ai.mentis_key_hint")}>
            <SecretInput value={key} hint={view.mentis_key_set ? view.mentis_key_hint ?? t("ai.key_kept") : null}
              onChange={(e) => setKey(e.target.value)} />
          </Row>
        )}
        <Row label={t("ai.mentis_wait")} hint={t("ai.mentis_wait_hint")}>
          <IntInput min={1} max={15} disabled={ro("mentis")}
            value={value("mentis").answer_minutes} onChange={(n) => set("mentis", { answer_minutes: n })} />
        </Row>
        <Row label={t("ai.mentis_consultations")} hint={t("ai.mentis_consultations_hint")}>
          <IntInput min={0} max={20} disabled={ro("mentis")}
            value={value("mentis").max_consultations} onChange={(n) => set("mentis", { max_consultations: n })} />
        </Row>
        {testMentis && !ro("mentis") && (
          <Row label={t("ai.test")}><TestButton endpoint={testMentis} body={{ url: value("mentis").url, key: key || null }} /></Row>
        )}
      </SetSection>
    ),
    knowledge_base: () => (
      <SetSection id="knowledge_base" title={t("ai.kb_title")} status={status("knowledge_base")}>
        <KnowledgeBase readOnly={ro("knowledge_base")} value={value("knowledge_base")} onChange={(v) => set("knowledge_base", v)} />
      </SetSection>
    ),
    automatic: () => (
      <SetSection id="automatic" title={t("ai.automatic_title")} status={status("automatic")}>
        <Row label={t("ai.automatic_enabled")}>
          <Toggle label={t("common.enabled")} disabled={ro("automatic")} checked={value("automatic").enabled}
            onChange={(v) => set("automatic", { enabled: v })} />
        </Row>
        <Row label={t("ai.min_severity")} hint={t("ai.min_severity_hint")}>
          <select className="input" disabled={ro("automatic") || !value("automatic").enabled} value={value("automatic").min_severity}
            onChange={(e) => set("automatic", { min_severity: e.target.value as AiValues["automatic"]["min_severity"] })}>
            {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
          </select>
        </Row>
      </SetSection>
    ),
    approval: () => (
      <SetSection id="approval" title={t("ai.approval_title")} status={status("approval")} intro={t("ai.approval_hint")}>
        <Row label={t("ai.approval_updates")}>
          <select className="input" disabled={ro("approval")} value={value("approval").source_updates}
            onChange={(e) => set("approval", { source_updates: e.target.value as AiValues["approval"]["source_updates"] })}>
            {(["approval", "automatic", "never"] as const).map((x) => <option key={x} value={x}>{t(`ai.approval_updates_${x}`)}</option>)}
          </select>
        </Row>
        <Row label={t("ai.approval_threshold")}>
          <IntInput min={50} max={100}
            disabled={ro("approval") || value("approval").source_updates !== "automatic"} value={value("approval").auto_min_confidence} onChange={(n) => set("approval", { auto_min_confidence: n })} />
        </Row>
        <Row label={t("ai.approval_queries")}>
          <select className="input" disabled={ro("approval")} value={value("approval").queries}
            onChange={(e) => set("approval", { queries: e.target.value as AiValues["approval"]["queries"] })}>
            {(["within_limits", "approval"] as const).map((x) => <option key={x} value={x}>{t(`ai.approval_queries_${x}`)}</option>)}
          </select>
        </Row>
        <Row label={t("ai.approval_closure")}><span className="set-fixed">{t("ai.approval_closure_value")}</span></Row>
      </SetSection>
    ),
    playbooks: () => (
      <SetSection id="playbooks" title={t("ai.playbooks_title")} status={status("playbooks")}>
        <Row label={t("ai.playbooks_enabled")} hint={t("ai.playbooks_hint")}>
          <Toggle label={t("common.enabled")} checked={value("playbooks").enabled} disabled={ro("playbooks")}
            onChange={(v) => set("playbooks", { enabled: v })} />
        </Row>
      </SetSection>
    ),
    investigation: () => (
      <SetSection id="investigation" title={t("ai.investigation_title")} status={status("investigation")}>
        <Row label={t("ai.investigation_instructions")} hint={t("ai.investigation_hint")} wide>
          <textarea className="input" rows={5} maxLength={4000} disabled={ro("investigation")} value={value("investigation").instructions}
            placeholder={t("ai.investigation_placeholder")} onChange={(e) => set("investigation", { instructions: e.target.value })} />
        </Row>
      </SetSection>
    ),
    queries: () => (
      <SetSection id="queries" title={t("ai.queries_title")} status={status("queries")} intro={t("ai.queries_hint")}>
        <Row label={t("ai.max_window_hours")}>
          <IntInput min={1} max={2160} disabled={ro("queries")} value={value("queries").max_window_hours} onChange={(n) => set("queries", { max_window_hours: n })} />
        </Row>
        <Row label={t("ai.max_rows")}>
          <IntInput min={1} max={50000} disabled={ro("queries")} value={value("queries").max_rows} onChange={(n) => set("queries", { max_rows: n })} />
        </Row>
        <Row label={t("ai.max_queries")} hint={t("ai.max_queries_hint")}>
          <IntInput min={1} max={200} disabled={ro("queries")} value={value("queries").max_queries} onChange={(n) => set("queries", { max_queries: n })} />
        </Row>
        <Row label={t("ai.max_queries_follow_up")} hint={t("ai.max_queries_follow_up_hint")}>
          <IntInput min={1} max={200} disabled={ro("queries")} value={value("queries").max_queries_follow_up} onChange={(n) => set("queries", { max_queries_follow_up: n })} />
        </Row>
        <Row label={t("ai.allowed_tables")} hint={t("ai.allowed_tables_hint")}>
          <textarea className="input mono" rows={3} disabled={ro("queries")} value={value("queries").allowed_tables.join("\n")}
            onChange={(e) => set("queries", { allowed_tables: e.target.value.split("\n") })} />
        </Row>
      </SetSection>
    ),
    data: () => (
      <SetSection id="data" title={t("ai.data_title")} status={status("data")}>
        <Row label={t("ai.raw_logs")} hint={enforced.no_raw_logs && !top ? t("ai.forbidden_by_platform") : t("ai.raw_logs_hint")}>
          <Toggle label={t("common.enabled")} checked={value("data").raw_logs} onChange={(v) => set("data", { raw_logs: v })}
            // Forbidden by the platform: a value stored before the rule can still be turned off.
            disabled={ro("data") || (enforced.no_raw_logs && !top && !value("data").raw_logs)} />
        </Row>
        {view.level === "organization" && (
          <Row label={t("ai.exclude_llm")} hint={t("ai.exclude_llm_hint")}>
            <Toggle label={t("common.enabled")} disabled={ro("data")} checked={value("data").exclude_llm}
              onChange={(v) => set("data", { exclude_llm: v })} />
          </Row>
        )}
      </SetSection>
    ),
    correlation: () => (
      <CorrelationSettings value={value("correlation")} readOnly={ro("correlation")} status={status("correlation")}
        onChange={(patch) => set("correlation", patch)} />
    ),
    tuning: () => (
      <SetSection id="tuning" title={t("ai.tuning_title")} status={status("tuning")} intro={t("ai.tuning_hint")}>
        <Row label={t("ai.tuning_enabled")}>
          <Toggle label={t("common.enabled")} checked={value("tuning").enabled} disabled={ro("tuning")}
            onChange={(v) => set("tuning", { enabled: v })} />
        </Row>
        <Row label={t("ai.tuning_min")}>
          <IntInput min={2} max={100} disabled={ro("tuning") || !value("tuning").enabled}
            value={value("tuning").min_false_positives} onChange={(n) => set("tuning", { min_false_positives: n })} />
        </Row>
        <Row label={t("ai.tuning_days")}>
          <IntInput min={1} max={180} disabled={ro("tuning") || !value("tuning").enabled}
            value={value("tuning").window_days} onChange={(n) => set("tuning", { window_days: n })} />
        </Row>
      </SetSection>
    ),
    limits: () => (
      <SetSection id="limits" title={t("ai.limits_title")} status={status("limits")} intro={t("ai.audit_note")}>
        <Row label={t("ai.analyses_per_hour")} hint={top ? undefined : t("ai.platform_max", { n: formatNumber(enforced.max_analyses_per_hour) })}>
          <IntInput min={0} disabled={ro("limits")} value={value("limits").analyses_per_hour} onChange={(n) => set("limits", { analyses_per_hour: n })} />
        </Row>
        <Row label={t("ai.tokens_per_day")} hint={top || !enforced.max_tokens_per_day ? t("ai.zero_no_limit")
          : `${t("ai.zero_no_limit")} ${t("ai.platform_max", { n: formatNumber(enforced.max_tokens_per_day) })}`}>
          <IntInput min={0} disabled={ro("limits")} value={value("limits").tokens_per_day} onChange={(n) => set("limits", { tokens_per_day: n })} />
        </Row>
      </SetSection>
    ),
    enforced: () => (
      <SetSection id="enforced" title={t("ai.enforced_title")} intro={t("ai.enforced_hint")}>
        <Row label={t("ai.forbid_raw_logs")}>
          <Toggle label={t("common.enabled")} checked={value("enforced").no_raw_logs} onChange={(v) => set("enforced", { no_raw_logs: v })} />
        </Row>
        <Row label={t("ai.max_analyses_per_hour")}>
          <IntInput min={0} value={value("enforced").max_analyses_per_hour} onChange={(n) => set("enforced", { max_analyses_per_hour: n })} />
        </Row>
        <Row label={t("ai.max_tokens_per_day")} hint={t("ai.zero_no_limit")}>
          <IntInput min={0} value={value("enforced").max_tokens_per_day} onChange={(n) => set("enforced", { max_tokens_per_day: n })} />
        </Row>
        <Row label={t("ai.max_parallel_runs")} hint={t("ai.max_parallel_runs_hint")}>
          <IntInput min={1} max={100} value={value("enforced").max_parallel_runs} onChange={(n) => set("enforced", { max_parallel_runs: n })} />
        </Row>
      </SetSection>
    ),
  };

  const groups = GROUPS.map((g) => ({ ...g, sections: g.sections.filter(has), models: g.id === "model" ? models : null }))
    .filter((g) => g.sections.length || g.models || (g.id === "prompts" && prompts));
  // One group at a time (sub-tabs, in the URL); changes are kept across groups until saved or discarded.
  const [params, setParams] = useSearchParams();
  const current = groups.find((g) => g.id === params.get("group")) ?? groups[0];
  const pick = (id: string) => setParams((p) => { const n = new URLSearchParams(p); n.set("group", id); n.delete("prompt"); n.delete("versions"); return n; }, { replace: true });
  const dirty = (g: typeof groups[number]) => g.sections.some((s) => JSON.stringify(draft[s] ?? null) !== JSON.stringify(base[s] ?? null))
    || (g.id === "knowledge" && !!mentisKey);

  return (
    <form className="set-content" onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }}>
      <div className="subtabs" role="tablist" aria-label={t("ai.title")} onKeyDown={(e) => {
        const i = groups.findIndex((g) => g.id === current.id);
        const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: groups.length - 1 }[e.key];
        if (next == null) return;
        e.preventDefault();
        const g = groups[(next + groups.length) % groups.length];
        pick(g.id);
        document.getElementById(`ai-tab-${g.id}`)?.focus();
      }}>
        {groups.map((g) => (
          <button key={g.id} id={`ai-tab-${g.id}`} type="button" role="tab" aria-selected={g.id === current.id}
            aria-controls="ai-tabpanel" tabIndex={g.id === current.id ? 0 : -1} onClick={() => pick(g.id)}>
            {t(`ai.group_${g.id}`)}{dirty(g) && <><span className="subtab-changed" aria-hidden="true" /><span className="sr-only">{t("ai.changed")}</span></>}
          </button>
        ))}
      </div>
      <ErrorAlert error={save.error} where={settingWhere(t)} />
      <div id="ai-tabpanel" role="tabpanel" aria-labelledby={`ai-tab-${current.id}`} className="set-content">
        {current.models}
        {current.id === "prompts" && prompts && <PromptsPanel endpoint={prompts} />}
        {current.sections.map((s) => <Fragment key={s}>{sections[s]()}</Fragment>)}
      </div>
      <SaveBar count={changed} saving={save.isPending}
        onDiscard={() => { setDraft(base); setKey(""); save.reset(); }} />
    </form>
  );
}

function KnowledgeBase({ readOnly, value, onChange }: {
  readOnly: boolean; value: AiValues["knowledge_base"]; onChange: (v: AiValues["knowledge_base"]) => void;
}) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["mentis-customers"], queryFn: () => api.get<{ id: string; name: string }[]>("/api/v1/ai/mentis/customers"),
    enabled: !readOnly, retry: false });
  return (
    <Row label={t("ai.kb")} hint={q.error ? t("ai.kb_unavailable") : t("ai.kb_hint")}>
      <select className="input" value={value.customer_id ?? ""} disabled={readOnly || !q.data}
        onChange={(e) => onChange({ customer_id: e.target.value || null, name: q.data?.find((c) => c.id === e.target.value)?.name ?? null })}>
        <option value="">{t("ai.kb_none")}</option>
        {value.customer_id && !q.data?.some((c) => c.id === value.customer_id) && <option value={value.customer_id}>{value.name ?? value.customer_id}</option>}
        {q.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select>
    </Row>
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
