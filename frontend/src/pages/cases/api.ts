import type { InvestigationSummary } from "../../api/types";

export type CaseReason = "duplicate" | "chain" | "manual";

export interface CaseItem {
  id: string;
  number: number;
  ref: string;
  title: string;
  reason: CaseReason;
  shared: string | null;
  severity: "critical" | "high" | "medium" | "low";
  alarm_count: number;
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
  severity: CaseItem["severity"];
  state: string;
  outcome: string | null;
  rule_name: string | null;
  created_at: string;
  investigation: InvestigationSummary | null;
}

export interface CaseDetail extends CaseItem {
  alarms: CaseAlarm[];
}
