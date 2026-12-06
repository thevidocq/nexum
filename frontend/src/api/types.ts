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
}

export interface TenantSettings {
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
export type AlarmState = "new" | "acknowledged" | "in_progress" | "waiting_organization" | "escalated" | "closed";
export type Outcome = "true_positive_malicious" | "true_positive_authorized" | "benign" | "false_positive" | "duplicate";
export type AlarmView = "open" | "unassigned" | "mine" | "waiting_organization" | "escalated" | "closed_recent" | "all";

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
  version: number;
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
}

export interface JournalEntry {
  id: string;
  type: "note" | "action" | "organization_communication" | "state_change" | "assignment" | "enrichment" | "mentis" | "ingestion" | "sync";
  body: string;
  author_id: string | null;
  author_label: string;
  organization_visible: boolean;
  details: Record<string, string | boolean | null> | null;
  created_at: string;
}

export interface AnalysisVersion {
  version: number;
  hypothesis: string | null;
  evidence: string | null;
  impact: string | null;
  recommendations: string | null;
  proposed_outcome: Outcome | null;
  author_label: string;
  created_at: string;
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
}
