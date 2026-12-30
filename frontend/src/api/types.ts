import type { Theme } from "../theme";

export type Language = "en" | "it";
export type TenantRole = "tenant_admin" | "soc_lead" | "analyst" | "viewer";
export type Role = TenantRole | "super_admin";

export interface Me {
  id: string;
  email: string;
  display_name: string;
  role: Role;
  permissions: string[];
  tenant_id: string | null;
  tenant_name: string | null;
  language: Language | null;
  theme: Theme;
  all_organizations: boolean;
  organization_ids: string[];
  mfa_enabled: boolean;
  mfa_required: boolean;
  // The alarm queue as the user last left it; null: the Open view.
  alarm_queue_state: AlarmQueueState | null;
}

/** The alarm queue's view, sort and filters, saved on the user's account. */
export interface AlarmQueueState {
  view: AlarmView;
  /** A column of the queue, "-" before it when descending. */
  sort: string;
  severity: Severity[];
  organization_id: string | null;
  connector_id: string | null;
  pool?: string | null;
  /** A relative time range ("rel:24h", "today"); fixed dates are not kept. */
  time?: string | null;
}

export interface TenantSettings {
  stalled_warn_hours: number;
  stalled_release_hours: number;
  name: string;
  default_language: Language;
  default_theme: Theme;
  version: number;
}

export interface LoginStep {
  step: "mfa" | "done";
  challenge?: string | null;
  enroll?: boolean;
  otpauth_uri?: string | null;
  secret?: string | null;
  qr_svg?: string | null;
}

export interface Link {
  url: string;
  expires_at: string;
}

export interface Organization {
  id: string;
  name: string;
  code: string;
  description: string | null;
  active: boolean;
  version: number;
  created_at: string;
}

export interface User {
  id: string;
  email: string;
  display_name: string;
  role: Role;
  status: "invited" | "active" | "disabled";
  language: Language | null;
  all_organizations: boolean;
  organization_ids: string[];
  mfa_required: boolean;
  mfa_enabled: boolean;
  locked: boolean;
  last_login_at: string | null;
  created_at: string;
  version: number;
}

export interface Tenant {
  id: string;
  name: string;
  slug: string;
  status: "active" | "suspended";
  default_language: Language;
  default_theme: Theme;
  simulated: boolean;
  version: number;
  created_at: string;
  users: number;
  organizations: number;
}

export interface AuditRecord {
  id: number;
  ts: string;
  tenant_id: string | null;
  actor_type: string;
  actor_id: string | null;
  actor_label: string | null;
  actor_ip: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  target_label: string | null;
  outcome: "succeeded" | "denied" | "failed";
  changes: Record<string, unknown> | null;
  request_id: string | null;
}

export interface SessionInfo {
  id: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  ip: string | null;
  user_agent: string | null;
  current: boolean;
}

export type Severity = "critical" | "high" | "medium" | "low";
export type AlarmState = "new" | "in_series" | "acknowledged" | "waiting_organization" | "escalated" | "closed";
export type Outcome = "true_positive_malicious" | "true_positive_authorized" | "benign" | "false_positive" | "duplicate";
export type AlarmView = "awaiting" | "needs_analyst" | "failed" | "running" | "open" | "unassigned" | "mine" | "stalled" | "waiting_organization"
  | "escalated" | "closed_recent" | "all";

export interface Ref {
  id: string;
  name: string;
}

export interface AlarmListItem {
  id: string;
  severity: Severity;
  title: string;
  state: AlarmState;
  outcome: Outcome | null;
  organization: Ref & { code: string };
  connector: Ref & { type: string };
  external_ref: string | null;
  owner: Ref | null;
  created_at: string;
  source_created_at: string | null;
  /** Hours an owned alarm has gone untouched (only in the Stalled view / when stalled). */
  stalled_hours?: number | null;
  version: number;
  /** The latest investigation (with AI use): the queue's *AI verdict* column, an occurrence's band. */
  investigation?: InvestigationSummary | null;
  case?: { id: string; ref: string } | null;
  /** The first alarm of the series this one is an occurrence of: it follows that alarm's investigation and closes
   *  with it. Occurrences are not rows of the queue. */
  duplicate?: { id: string; ref: string | null } | null;
  /** The first alarm of a series: how many occurrences it has, and when the latest came. */
  occurrences?: number;
  last_occurrence_at?: string | null;
  /** In no case: the closed, old or full one it is related to (alarm page only). */
  follows?: { id: string; ref: string } | null;
  /** Its role in its case's chain (alarm page only). */
  case_role?: string | null;
}

export interface InvestigationSummary {
  status: "queued" | "running" | "succeeded" | "failed";
  review_state: ReviewState | null;
  error_code: string | null;
  outcome: Outcome | null;
  confidence: number | null;
  open_questions: number;
}

export interface AlarmPage {
  items: AlarmListItem[];
  next_cursor: string | null;
  total: number;
}

export interface AlarmEntity {
  type: string;
  value: string;
  details: Record<string, unknown> | null;
}

export interface Alarm extends AlarmListItem {
  description: string | null;
  source_type: string;
  source_severity: string | null;
  source_status: string | null;
  rule_name: string | null;
  external_url: string | null;
  mitre_tactics: string[];
  mitre_techniques: string[];
  products: string[];
  duplicate_of: string | null;
  acknowledged_at: string | null;
  closed_at: string | null;
  first_event_at: string | null;
  last_event_at: string | null;
  source_updated_at: string;
  entities: AlarmEntity[];
  /** The occurrences of its series, oldest first (on the first alarm of a series). */
  series: Occurrence[];
}

/** An occurrence of a series: an alarm of the same rule on the same entity, imported after the first one. */
export interface Occurrence {
  id: string;
  ref: string | null;
  external_url: string | null;
  state: AlarmState;
  created_at: string;
}

export interface JournalEntry {
  id: string;
  type: "note" | "action" | "organization_communication" | "state_change" | "assignment" | "enrichment" | "mentis" | "ingestion" | "sync";
  body: string;
  author_id: string | null;
  author_label: string;
  organization_visible: boolean;
  details: Record<string, string | number | boolean | string[] | null> | null;
  created_at: string;
  /** In the timeline of a case: the alarm it is about. */
  alarm_id?: string;
  alarm_ref?: string | null;
}

export interface RelatedAlarm {
  id: string;
  external_ref: string | null;
  title: string;
  severity: Severity;
  state: AlarmState;
  outcome: Outcome | null;
  created_at: string;
  shared: string[];
}

export interface RelatedAlarms {
  total: number;
  days: number;
  items: RelatedAlarm[];
}

export interface ConnectorField {
  name: string;
  kind: "text" | "secret" | "select" | "number" | "bool";
  required: boolean;
  options: string[];
  default: string | number | boolean | null;
  max_length: number;
}

export interface ConnectorType {
  type: string;
  category: "siem" | "edr";
  fields: ConnectorField[];
  source_severities: string[];
  default_severity_map: Record<string, Severity>;
}

export type Health = "unknown" | "healthy" | "degraded" | "failing" | "disabled";

export interface Connector {
  id: string;
  type: string;
  name: string;
  organization: Ref;
  enabled: boolean;
  simulated: boolean;
  settings: Record<string, string | number | boolean>;
  secrets_set: string[];
  secret_hints?: Record<string, string>;
  poll_interval_s: number;
  min_severity: Severity;
  severity_map: Record<string, Severity>;
  import_closed: boolean;
  initial_lookback_hours: number;
  version: number;
  created_at: string;
  state: {
    health: Health;
    last_run_at: string | null;
    last_success_at: string | null;
    consecutive_failures: number;
    circuit_open_until: string | null;
    last_error_code: string | null;
    last_error_message: string | null;
    last_ingestion_lag_ms: number | null;
  } | null;
  alarms_24h: number;
}

export interface ConnectorRun {
  id: string;
  kind: "fetch" | "sync" | "test";
  status: "running" | "succeeded" | "partial" | "failed" | "skipped";
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  fetched: number;
  created: number;
  updated: number;
  unchanged: number;
  filtered: number;
  quarantined: number;
  http_calls: number;
  rate_limited: number;
  retries: number;
  ingestion_lag_ms: number | null;
  error_code: string | null;
  error_message: string | null;
}

export interface ConnectorErrorRow {
  id: number;
  run_id: string;
  ts: string;
  operation: string;
  endpoint: string | null;
  http_status: number | null;
  vendor_code: string | null;
  error_code: string;
  attempt: number;
  will_retry: boolean;
  message: string | null;
}

export interface QuarantineRow {
  id: number;
  run_id: string | null;
  ts: string;
  external_id: string | null;
  error: string;
  occurrences: number;
  last_seen_at: string;
}

export interface PlatformStatus {
  generated_at: string;
  components: { name: string; status: string; detail: string | null }[];
  instances: { service: string; instance: string; version: string; seen_at: string; leader: boolean | null }[];
  jobs: { queued: number | null; pending: number | null };
  tenants: { id: string; name: string; simulated: boolean; sources: number; healthy: number; degraded: number; failing: number; alarms_24h: number }[];
}

export type AiLevel = "platform" | "tenant" | "organization";
export type AiSection = "provider" | "mentis" | "knowledge_base" | "automatic" | "data" | "limits" | "queries" | "approval" | "investigation" | "correlation" | "tuning" | "playbooks" | "verdict_check" | "enforced";
export type AiValues = {
  provider: { provider_id: string | null };
  mentis: { url: string | null; answer_minutes: number; max_consultations: number };
  knowledge_base: { customer_id: string | null; name: string | null };
  automatic: { enabled: boolean; min_severity: Severity };
  data: { raw_logs: boolean; exclude_llm: boolean };
  limits: { analyses_per_hour: number; tokens_per_day: number };
  queries: { allowed_tables: string[]; max_window_hours: number; max_rows: number; max_queries: number; max_queries_follow_up: number; max_queries_check: number };
  investigation: { instructions: string };
  approval: { source_updates: "approval" | "automatic" | "never"; auto_min_confidence: number; queries: "within_limits" | "approval" };
  correlation: {
    enabled: boolean; duplicate_window_hours: number; grouping: boolean;
    group_entities: ("account" | "host" | "ip" | "mailbox")[]; idle_hours: number; max_age_days: number;
    ip_window_hours: number; host_window_hours: number; max_alarms: number; hub_threshold: number; max_candidates: number; case_analyses: number;
    closed_case: "linked" | "reopen"; apply_verdict_to_case: boolean;
  };
  tuning: { enabled: boolean; min_false_positives: number; window_days: number };
  playbooks: { enabled: boolean };
  /** Edited one value at a time on the Guardrails page. */
  guardrails: Record<string, unknown>;
  verdict_check: { mode: "warn" | "block" | "off"; provider_id: string | null; correct: boolean };
  /** max_tokens_per_day 0: no maximum. max_parallel_runs: AI investigations running at once on the platform. */
  enforced: { no_raw_logs: boolean; max_analyses_per_hour: number; max_tokens_per_day: number; max_parallel_runs: number };
};

export interface AiLevelView {
  level: AiLevel;
  version: number;
  sections: AiSection[];
  own: Partial<AiValues>;
  effective: AiValues;
  source: Record<AiSection, "default" | AiLevel>;
  inherited: AiValues;
  inherited_source: Record<AiSection, "default" | AiLevel>;
  enforced: AiValues["enforced"];
  mentis_key_set: boolean;
  mentis_key_hint: string | null;
  notes: string[];
  providers?: AiProvider[];
}

/** A guardrail at one level (GET …/guardrails). `value`: none for a fixed one and for a switch. */
export type GuardrailValue = number | string | string[] | null;
export interface GuardrailState { active: boolean; value: GuardrailValue }
export interface Guardrail extends GuardrailState {
  key: string;
  group: "verdict" | "queries" | "actions" | "cases" | "usage";
  kind: "fixed" | "switch" | "number" | "choice" | "tables";
  default_active: boolean;
  default_value: GuardrailValue;
  custom: boolean;
  switchable: boolean;
  locked: boolean;
  low: number;
  high: number;
  unit: string;
  options: string[];
  /** Interventions of the last 30 days and their trend: of an organization, when they are counted. */
  hits: number | null;
  trend: number[] | null;
  differing: ({ id: string; name: string } & GuardrailState)[];
}
/** A rule of an organization: when every condition holds on an alarm, the actions apply. */
export type RuleField = "host" | "account" | "ip" | "detection" | "severity" | "outcome";
export type RuleOperator = "one_of" | "starts_with" | "contains";
export type RuleActionType = "analyst" | "min_severity" | "no_automatic" | "no_duplicate";
export interface RuleCondition { field: RuleField; op: RuleOperator; values: string[] }
export interface RuleAction { type: RuleActionType; value?: string | null }
export interface RuleContent { name: string; conditions: RuleCondition[]; actions: RuleAction[] }
export interface GuardrailRule extends RuleContent {
  id: string;
  enabled: boolean;
  version: number;
  hits: number;
  trend: number[];
}
export interface AlarmRef { alarm_id: string; ref: string | null; title: string; detail: string | null; at: string }
export interface RuleDetail {
  recent: AlarmRef[];
  changes: { at: string; by: string | null; action: "created" | "updated" | "deleted" }[];
}
export interface RulePreview { count: number; alarms: AlarmRef[] }
export interface GuardrailsView {
  level: AiLevel;
  version: number;
  items: Guardrail[];
  /** Of an organization. */
  rules: GuardrailRule[];
  last_change: { at: string; by: string | null } | null;
}
export interface GuardrailDetail {
  recent: AlarmRef[];
  changes: { at: string; by: string | null; before: GuardrailState; after: GuardrailState }[];
}

export type ProviderKind = "anthropic" | "openai" | "mistral" | "azure_openai" | "openai_compatible";

export interface AiProvider {
  id: string;
  scope: "tenant" | "platform";
  name: string;
  kind: ProviderKind;
  model: string;
  endpoint: string | null;
  api_version: string | null;
  context_window: number;
  /** The longest reply, its reasoning included; null: automatic, from the context window. */
  max_reply_tokens: number | null;
  reasoning: Reasoning;
  key_set: boolean;
  key_hint?: string | null;
  shared: boolean;
  enabled: boolean;
  version: number;
}

export interface ProviderKindInfo { kind: ProviderKind; default_endpoint: string | null }

/** How much a model reasons before it answers: "default" sends nothing (the model's own behaviour). */
export type Reasoning = "default" | "off" | "low" | "medium" | "high";

export interface ProviderModels { ok: boolean; models: { id: string; label: string; context_window?: number | null }[]; error_code: string | null; message: string | null }

/** A model's context window as its server says it: "ollama" a num_ctx set on the model, "ollama_max" the model's
 *  maximum (Ollama may serve it with less). Empty when the provider does not say it. */
export interface ModelLimits { context_window?: number | null; source?: "provider" | "ollama" | "ollama_max" }

export interface AiTest { ok: boolean; error_code: string | null; message: string | null; duration_ms: number | null }


/** System status of the tenant (GET /api/v1/status): the whole Nexum stack as it serves this tenant. */
export type StackState = "ok" | "degraded" | "failing";
export type ServiceState = "ok" | "errors" | "failing" | "idle" | "unconfigured" | "off";
export interface TenantStatus {
  generated_at: string;
  overall: StackState;
  platform: { name: "api" | "worker" | "scheduler" | "database" | "redis" | "queue"; status: "ok" | "failing"; detail: string | null;
    count: number | null; queued: number | null; pending: number | null }[];
  ai: { key: string; kind: "llm" | "mentis"; uses: string[]; label: string; status: ServiceState;
    last_ok_at: string | null; last_error_at: string | null; last_error_code: string | null;
    requests_24h: number; errors_24h: number; p95_ms: number | null; tokens_today: number }[];
  tokens: { today: number; limit: number | null };
  integrations: { id: string; name: string; organization: Ref; plugin_label: string; status: ServiceState;
    last_action_at: string | null; sent_24h: number; failed_24h: number; last_error_code: string | null }[];
  pipeline: { name: "analyses" | "grouping" | "source_updates" | "playbooks" | "quarantine"; status: "ok" | "degraded" | "failing";
    waiting: number; running: number | null; failed_24h: number; last_at: string | null; oldest_at: string | null }[];
}

// --- Investigation agent ------------------------------------------------------------------------------------

/** `in_case`: made for the case the alarm is in, whose verdict decides it. `superseded`: the verdict of a case whose main
 *  alarm left it. */
export type ReviewState = "awaiting" | "needs_analyst" | "approved" | "rejected" | "in_case" | "superseded";
export type ReviewView = "awaiting" | "needs_analyst" | "running" | "approved_today" | "all";
export type StepKind = "request" | "triage" | "plan" | "query" | "context" | "lookup" | "related" | "verdict" | "analysis";
export type StepStatus = "ok" | "running" | "held" | "dismissed" | "refused" | "failed";

/** The verdict check: rules (level 1) and the checker model (level 2). */
export interface VerdictCheck {
  mode: "warn" | "block" | "off";
  status: "ok" | "issues";
  judge: "ok" | "unavailable" | "off";
  issues: { level: 1 | 2; code: "unknown_value" | "main_alarm_absent" | "evidence_without_step" | "queries_waiting" | "not_main_alarm" | "unsupported" | "wording"; value?: string; text?: string; n?: number; ns?: number[] }[];
  /** Statements that could not change the decision (0.4); missing in earlier checks. */
  minor?: { level: 2; code: "unsupported" | "wording" | "unexplored"; text?: string }[];
  checker: string | null;
  /** `judge` unavailable: why the checker gave no report (an error code). */
  reason?: string;
  retried?: boolean;
}

export interface Verdict {
  check?: VerdictCheck;
  outcome: Outcome | null;
  confidence: number;
  summary: string;
  analysis: string | null;
  evidence: { n: number; finding: string; steps: number[] }[];
  /** A list since 0.5; earlier verdicts hold one text. */
  recommendations: string[] | string | null;
  /** The organization's knowledge base (Mentis) sources the verdict cites as [n]. */
  sources?: string[];
  source_update: { comment: string };
  needs_analyst: boolean;
  /** The organization's rules that leave this verdict to an analyst. */
  rules?: string[];
  questions?: { question: string; source?: "classification" | "analyst"; by?: string | null; status: "confirmed" | "ruled_out" | "inconclusive" | "unverified"; answer: string | null; steps: number[] }[];
  category?: string | null;
  /** The severity the verdict gives the alarm (0.7), against the alarm's own; shown only. */
  severity?: { from: Severity; to: Severity; change: "confirmed" | "raised" | "lowered"; reason: string | null;
    /** The related incidents that raise it; none on earlier verdicts. */
    incidents?: { alarm_id: string; ref: string | null; title: string }[] } | null;
  initial_category?: string | null;
  reclassification_reason?: string | null;
  /** The attack graph (0.7): what happened, as events citing their steps; absent on earlier verdicts. */
  events?: AttackEvent[];
  /** The alarms the investigation linked to this one (0.6) and, since 0.9, the ones it assessed. */
  chain?: { role: string | null; alarms: { alarm_id: string; ref: string | null; title: string; role: string; reason?: string | null }[];
    assessed?: string[];
    /** Why each alarm assessed and not linked is not part of the attack. */
    left_out?: { alarm_id: string; reason: string }[] } | null;
}

export type AttackEventStatus = "confirmed" | "suspected" | "ruled_out";

export interface AttackEvent {
  title: string;
  /** When (ISO); none for a ruled-out hypothesis. */
  at: string | null;
  status: AttackEventStatus;
  steps: number[];
  /** A MITRE ATT&CK tactic, as a label. */
  tactic: string | null;
  entities: string[];
}

export interface InvestigationStep {
  seq: number;
  kind: StepKind;
  status: StepStatus;
  version: number;
  created_at: string;
  // request: text, by; plan: text; query: query, purpose, start, end, tables, columns, row_count, truncated, sample,
  // open_url, reason, message, approved_by, edited, dismissed_by; context: question, answer, sources, error_code;
  // related: value, count, items; verdict: the Verdict; analysis (of another alarm of the case): alarm_id, ref, title,
  // outcome, confidence, category, severity, summary, evidence, with.
  data: Record<string, any>;
}

export interface Investigation {
  id: string;
  /** What it is about; of a case, the alarm of its main threat. */
  alarm_id: string;
  /** It gives the verdict of this case. */
  case_id: string | null;
  trigger: "manual" | "automatic" | "case";
  status: "queued" | "running" | "succeeded" | "failed";
  mode: string;
  question: string | null;
  /** The language model that answered: its provider's name then, and the model (none before it was recorded). */
  provider_name?: string | null;
  model?: string | null;
  /** The prompts it used: the release of the originals, and the customized ones with their version. */
  prompts?: { release: string; custom: { key: string; level: "platform" | "tenant"; version: number }[] } | null;
  /** The investigation this run belongs to: its first run's id (a follow-up continues it). */
  investigation_id: string;
  /** Succeeded: the verdict and the run's figures. Failed or stopped: what was done until then (no verdict). */
  result: { verdict?: Verdict; mode?: string; notes?: string[]; queries?: number; held?: number } | null;
  error_code: string | null;
  error_message: string | null;
  requested_label: string;
  created_at: string;
  started_at: string | null;
  /** Queued: over a usage limit, it is looked at again then. */
  not_before?: string | null;
  finished_at: string | null;
  review_state: ReviewState | null;
  reviewed_label: string | null;
  reviewed_at: string | null;
  review_reason: string | null;
  /** `head`: the first line it was sent with, when it went to several incidents of a case. */
  approved_update: { comment: string; edited: boolean; automatic?: boolean; head?: string } | null;
  version: number;
  steps: InvestigationStep[];
  /** One per alarm the approval was sent for (of a case, several). */
  source_updates: SourceUpdate[];
  source_update_policy: "approval" | "automatic" | "never" | null;
  /** What an approval closes, and where. */
  closes_on_approval?: "source" | "nexum" | "off" | null;
  source_accepts_updates: boolean | null;
  /** On a case's run: the alarms of the case, each with its own investigation. */
  analyses?: CaseAnalysis[];
  /** Running: what the run is doing now (since: epoch seconds). */
  activity?: { kind: "model" | "mentis" | "query"; detail: string | null; since: number } | null;
  /** Queued: its place in the platform's queue, 1 is the next one to start. */
  queue?: QueuePlace | null;
}

export interface QueuePlace { position: number; total: number }

/** An alarm of a case in its classification (`data.alarms` of the step). */
export interface CaseAlarmLine {
  alarm_id: string;
  ref: string | null;
  title: string;
  main: boolean;
  analysed: boolean;
  outcome?: Outcome | null;
  with?: string[];
  why: string | null;
}

export interface CaseAnalysis {
  /** None for an alarm with no investigation of its own (`here`). */
  run_id: string | null;
  alarm_id: string;
  ref: string | null;
  title: string;
  /** `here`: the case's investigation itself assesses it. */
  status: Investigation["status"] | "here";
  /** Queued: over a usage limit, it waits for room. */
  waits_for_room?: boolean;
  /** Investigated before this run, and not again. */
  kept?: boolean;
  /** The alarms like it, which its investigation stands for. */
  with?: string[];
  with_ids?: string[];
  outcome: Outcome | null;
  confidence: number | null;
  error_code: string | null;
  started_at: string | null;
  finished_at: string | null;
  /** Queued: its place in the platform's queue. */
  queue?: QueuePlace | null;
}

export interface SourceUpdate {
  id: string;
  alarm_id: string;
  ref: string | null;
  status: "pending" | "sending" | "sent" | "dead";
  attempts: number;
  sent_at: string | null;
  next_attempt_at: string;
  last_error_code: string | null;
  created_label: string;
  version: number;
}

export interface ReviewItem {
  alarm_id: string;
  title: string;
  severity: Severity;
  state: AlarmState;
  external_ref: string | null;
  organization: string;
  alarm_created_at: string;
  investigation: Investigation;
  triage: Triage | null;
}

export interface Triage {
  category: string;
  hypothesis: string;
  severity: Severity | null;
  rationale: string | null;
  questions: string[];
  classified: boolean;
}
