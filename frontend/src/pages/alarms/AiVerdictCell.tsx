import { useTranslation } from "react-i18next";
import type { InvestigationSummary } from "../../api/types";

/** The queue's *AI verdict* column: where the alarm's latest investigation stands, in the terms of the review views, with
 *  the outcome (or the questions still open) under it. Text only. */
export function AiVerdictCell({ inv, outcomeFirst }: { inv?: InvestigationSummary | null; outcomeFirst?: boolean }) {
  const { t } = useTranslation();
  if (!inv) return <td className="muted">—</td>;
  const outcome = inv.outcome ? t(`outcome.${inv.outcome}`) : inv.status === "succeeded" ? t("investigation.undetermined") : null;
  const pct = inv.confidence != null ? ` ${Math.round(inv.confidence * 100)}%` : "";
  let label: string, sub: string | null = null, cls = "";
  if (inv.status === "queued" || inv.status === "running") {
    label = t("review.state_running");
  } else if (inv.status === "failed") {
    label = t(inv.error_code === "stopped" || inv.error_code === "interrupted" ? "alarms.ai_stopped" : "alarms.ai_failed");
    cls = "muted";
  } else if (inv.review_state === "needs_analyst") {
    label = t("review.state_needs_analyst");
    sub = inv.open_questions > 0 ? t("alarms.ai_open_questions", { count: inv.open_questions }) : outcome;
    cls = "warn-text";
  } else if (inv.review_state === "awaiting") {
    label = t("review.state_awaiting");
    sub = outcome ? outcome + pct : null;
  } else if (inv.review_state === "in_case") {
    label = t("review.state_in_case");
    sub = outcome ? outcome + pct : null;
  } else if (inv.review_state === "superseded") {
    label = t("review.state_superseded");
    cls = "muted";
  } else {
    label = t(inv.review_state === "rejected" ? "review.state_rejected" : "review.state_approved");
    sub = outcome;
  }
  // In the list of the cases what the verdict says comes first, then where it stands.
  if (outcomeFirst && outcome && inv.status === "succeeded" && !["rejected", "superseded"].includes(inv.review_state ?? "")) {
    return (
      <td className="ai-verdict-cell">
        <div className={inv.outcome === "true_positive_malicious" ? "danger-text" : ""}>{outcome}{pct}</div>
        <div className={`alarm-sub ${cls}`}>{label}</div>
      </td>
    );
  }
  return (
    <td className="ai-verdict-cell">
      <div className={cls}>{label}</div>
      {sub && <div className="alarm-sub">{sub}</div>}
    </td>
  );
}
