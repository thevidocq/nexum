import { useTranslation } from "react-i18next";
import type { InvestigationSummary } from "../../api/types";

/** The *AI verdict* column of the alarm queue and of the cases: what the verdict says, then where it stands. Without a
 *  verdict to read (going on, stopped, rejected, superseded), only where it stands. Text only; in full in the tooltip. */
export function AiVerdictCell({ inv }: { inv?: InvestigationSummary | null }) {
  const { t } = useTranslation();
  if (!inv) return <td className="muted">—</td>;
  if (inv.status === "queued" || inv.status === "running") return <td className="ai-verdict-cell">{t("review.state_running")}</td>;
  if (inv.status === "failed") {
    const stopped = inv.error_code === "stopped"; // interrupted by a restart is a failure, as on its page
    return <td className="ai-verdict-cell muted">{t(stopped ? "alarms.ai_stopped" : "alarms.ai_failed")}</td>;
  }
  const state = t(`review.state_${inv.review_state ?? "approved"}`);
  if (inv.review_state === "rejected" || inv.review_state === "superseded") return <td className="ai-verdict-cell muted">{state}</td>;
  const pct = inv.outcome && inv.confidence != null ? ` ${Math.round(inv.confidence * 100)}%` : "";
  const outcome = inv.outcome ? t(`outcome_short.${inv.outcome}`) : t("investigation.undetermined");
  const waits = inv.review_state === "needs_analyst";
  const full = [(inv.outcome ? t(`outcome.${inv.outcome}`) : outcome) + pct, state,
    waits && inv.open_questions > 0 ? t("alarms.ai_open_questions", { count: inv.open_questions }) : null].filter(Boolean).join(" · ");
  return (
    <td className="ai-verdict-cell" title={full}>
      <div className={inv.outcome === "true_positive_malicious" ? "danger-text" : ""}>{outcome}{pct}</div>
      <div className={`alarm-sub ${waits ? "warn-text" : ""}`}>{state}</div>
    </td>
  );
}
