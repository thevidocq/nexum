import type { InvestigationSummary, Severity } from "../../api/types";

export type CaseView = "awaiting" | "needs_analyst" | "running" | "open" | "mine" | "all";

/** The case's lead alarm: the one whose investigation built the case; its verdict, state and owner are the case's. */
export interface CaseLead {
  id: string;
  ref: string | null;
  state: string;
  outcome: string | null;
  owner: { id: string; name: string } | null;
  version: number;
  investigation: InvestigationSummary | null;
}

export interface CaseItem {
  id: string;
  number: number;
  ref: string;
  /** English form of the name; the UI builds its own from `subjects` (caseName). */
  title: string;
  subjects: string[];
  reason: "chain" | "manual" | "duplicate";
  severity: Severity;
  alarm_count: number;
  duplicate_count: number;
  tactics: string[];
  first_event_at: string | null;
  last_event_at: string | null;
  lead_alarm_id: string | null;
  lead: CaseLead | null;
  organization_id: string;
  organization: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface CaseAlarm {
  id: string;
  ref: string | null;
  title: string;
  severity: Severity;
  state: string;
  outcome: string | null;
  rule_name: string | null;
  role: string | null;
  mitre_tactics: string[];
  products: string[];
  first_event_at: string;
  created_at: string;
  investigation: InvestigationSummary | null;
  duplicate_of: { id: string; ref: string | null } | null;
}

export interface CaseEntity {
  type: string;
  value: string;
  alarms: string[];
  duplicates: string[];
}

export interface CaseDetail extends CaseItem {
  products: string[];
  entities: CaseEntity[];
  alarms: CaseAlarm[];
}

/** "InitialAccess" → "Initial Access" (sources write MITRE tactics without spaces). */
export function tacticLabel(tactic: string): string {
  return tactic.replace(/([a-z])([A-Z])/g, "$1 $2");
}
