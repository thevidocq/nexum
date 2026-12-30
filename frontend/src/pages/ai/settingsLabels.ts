import type { TFunction } from "i18next";

/** The labels the settings page shows for each section and field the server may name in `invalid_ai_setting`, so the
 *  error says where to look ("Duplicates and cases › IP address window"). */
const SECTIONS: Record<string, string> = {
  provider: "ai.provider_title", mentis: "Mentis", verdict_check: "ai.check_title", knowledge_base: "ai.kb_title",
  automatic: "ai.automatic_title", investigation: "ai.investigation_title", correlation: "ai.correlation_title",
  tuning: "ai.tuning_title", playbooks: "ai.playbooks_title", enforced: "ai.enforced_title",
};
const FIELDS: Record<string, string> = {
  duplicate_window_hours: "ai.correlation_duplicate_window", idle_hours: "ai.correlation_idle",
  max_age_days: "ai.correlation_max_age", ip_window_hours: "ai.correlation_ip_window", host_window_hours: "ai.correlation_host_window",
  max_candidates: "ai.correlation_max_candidates", case_analyses: "guardrails.name.case_analyses", group_entities: "ai.correlation_entities",
  closed_case: "ai.correlation_closed_case", min_false_positives: "ai.tuning_min", window_days: "ai.tuning_days",
  min_severity: "ai.min_severity", mode: "ai.check_mode", provider_id: "ai.provider", answer_minutes: "ai.mentis_wait",
  max_consultations: "ai.mentis_consultations", url: "ai.endpoint", customer_id: "ai.kb",
  instructions: "ai.investigation_instructions", max_analyses_per_hour: "ai.max_analyses_per_hour",
  max_tokens_per_day: "ai.max_tokens_per_day", max_parallel_runs: "ai.max_parallel_runs", mentis_key: "ai.api_key",
  no_raw_logs: "ai.forbid_raw_logs", grouping: "ai.correlation_grouping",
};

export function settingWhere(t: TFunction) {
  return (details: Record<string, unknown>): string | null => {
    const section = typeof details.section === "string" ? details.section : null;
    const field = typeof details.field === "string" ? details.field : null;
    const label = (map: Record<string, string>, name: string) => (map[name] ? (map[name].includes(".") ? t(map[name]) : map[name]) : name);
    const parts = [section && label(SECTIONS, section), field && label(FIELDS, field)].filter(Boolean);
    return parts.length ? parts.join(" › ") : null;
  };
}
