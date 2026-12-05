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
  all_customers: boolean;
  customer_ids: string[];
  mfa_enabled: boolean;
  mfa_required: boolean;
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

export interface Customer {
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
  all_customers: boolean;
  customer_ids: string[];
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
  version: number;
  created_at: string;
  users: number;
  customers: number;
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
