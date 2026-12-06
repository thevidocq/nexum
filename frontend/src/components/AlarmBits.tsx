import { useTranslation } from "react-i18next";
import type { AlarmState, Health, Outcome, Severity } from "../api/types";

export const SEVERITIES: Severity[] = ["critical", "high", "medium", "low"];
export const OUTCOMES: Outcome[] = ["true_positive_malicious", "true_positive_authorized", "benign", "false_positive", "duplicate"];

export function SeverityLabel({ severity }: { severity: Severity }) {
  const { t } = useTranslation();
  return (
    <span className="sev">
      <span className={`sq ${severity}`} aria-hidden="true" />
      {t(`severity.${severity}`)}
    </span>
  );
}

// Colour only for the state that needs attention; severity carries the rest.
const STATE_CLASS: Record<AlarmState, string> = {
  new: "",
  acknowledged: "",
  in_progress: "",
  waiting_organization: "",
  escalated: "danger",
  closed: "",
};

export function StateTag({ state }: { state: AlarmState }) {
  const { t } = useTranslation();
  return <span className={`tag ${STATE_CLASS[state]}`}>{t(`state.${state}`)}</span>;
}

export function HealthLabel({ health }: { health: Health }) {
  const { t } = useTranslation();
  return (
    <span className="sev">
      <span className={`dot ${health}`} aria-hidden="true" />
      {t(`health.${health}`)}
    </span>
  );
}

/** A random key for Idempotency-Key. crypto.randomUUID exists only in secure contexts; getRandomValues always does. */
export function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}
