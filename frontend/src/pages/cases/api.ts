import type { AlarmState, InvestigationSummary, Outcome, Severity } from "../../api/types";

export type CaseView = "to_verify" | "awaiting" | "needs_analyst" | "failed" | "running" | "open" | "mine" | "all";

export interface CaseItem {
  id: string;
  number: number;
  ref: string;
  /** English form of the name; the UI builds its own from `subjects` (caseName). */
  title: string;
  /** Given by an analyst; null: named after its subjects. */
  name: string | null;
  subjects: string[];
  reason: "chain" | "manual" | "duplicate" | "grouping";
  /** to_verify until the analyst approves its verdict, then confirmed. */
  status: "to_verify" | "confirmed";
  /** Its alarms still to verify (duplicates excluded). */
  to_verify: number;
  severity: Severity;
  alarm_count: number;
  duplicate_count: number;
  tactics: string[];
  first_event_at: string | null;
  last_event_at: string | null;
  /** The case's own; its open alarms follow them. */
  state: AlarmState;
  outcome: string | null;
  owner: { id: string; name: string } | null;
  /** Its latest investigation, which gives its verdict. */
  investigation: InvestigationSummary | null;
  /** The alarm its verdict is about: the most serious threat found. */
  main_alarm_id: string | null;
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
  case_status: "to_verify" | "confirmed" | null;
  /** Its source incident had an update already: the approval of the case sends it no other. */
  source_updated: boolean;
  /** Open, and no investigation has been about it nor about one like it. */
  not_analysed: boolean;
  /** What its own analysis found (null outcome: undetermined); null where the case's investigation is about it. */
  found: { outcome: Outcome | null } | null;
}

/** An alarm matched this case and another one: merging them is proposed, never done automatically. */
export interface MergeProposal {
  id: string;
  case_id: string;
  ref: string;
  title: string;
  /** Given by an analyst; null: named after its subjects. */
  name: string | null;
  subjects: string[];
  version: number;
  alarm_ref: string | null;
  created_at: string;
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
  /** The closed, old or full case this one continues. */
  continues: { id: string; ref: string } | null;
  merge_proposals: MergeProposal[];
  /** Other open cases with alarms that the verdict ties to this attack. */
  same_attack?: { case_id: string; ref: string; name: string | null; subjects: string[]; version: number; alarms: { id: string; ref: string | null; title: string }[] }[];
  /** Approving its verdict sends the update to every alarm it confirms (else to the main one only). */
  applies_verdict: boolean;
  /** The alarms the verdict assessed and left out leave the case at the approval (a guardrail). */
  drops_left_out: boolean;
  /** All its alarms come from the same connector. */
  one_source: boolean;
}

/** "InitialAccess" → "Initial Access" (sources write MITRE tactics without spaces). */
export function tacticLabel(tactic: string): string {
  return tactic.replace(/([a-z])([A-Z])/g, "$1 $2");
}
