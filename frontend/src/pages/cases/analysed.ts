import type { CaseAnalysis } from "../../api/types";
import type { CaseAlarm } from "./api";

type T = (key: string, opts?: Record<string, unknown>) => string;

/** The agent has given a verdict on the alarm. */
export function isAnalysed(a: Pick<CaseAlarm, "investigation">): boolean {
  const inv = a.investigation;
  return inv?.status === "succeeded" && inv.review_state !== "rejected" && inv.review_state !== "superseded";
}

/** A verdict in a line of a list: "Malicious 95%". */
export function shortOutcome(v: { outcome?: string | null; confidence?: number | null }, t: T): string {
  return `${v.outcome ? t(`outcome_short.${v.outcome}`) : t("investigation.undetermined")} ${Math.round((v.confidence ?? 0) * 100)}%`;
}

/** Where the analysis of an alarm of the case is: its verdict, or why there is none. */
export function analysisText(a: Pick<CaseAlarm, "investigation">, t: T): string {
  const inv = a.investigation;
  if (!inv) return t("cases.not_analysed");
  if (inv.review_state === "rejected" || inv.review_state === "superseded") return t(`review.state_${inv.review_state}`);
  if (inv.status === "succeeded") return shortOutcome(inv, t);
  if (inv.status === "failed") return t(inv.error_code === "stopped" ? "investigation.out_stopped" : "investigation.out_failed");
  return t(inv.status === "running" ? "investigation.out_running" : "investigation.out_queued");
}

/** Something is at work on the alarm now: an analysis of its own, or the investigation of its case. */
export function underWay(a: Pick<CaseAnalysis, "status" | "going">): boolean {
  return a.status === "running" || (a.status === "here" && !!a.going);
}

/** The analysis of an alarm in an investigation of its case: its own while that goes on (`busy`; then the alarm has its verdict),
 *  or the alarm it is assessed with, also once it is over (`going`: not yet). */
export function analysisIn(a: Pick<CaseAlarm, "id" | "ref">, analyses: CaseAnalysis[], busy = true): { own?: CaseAnalysis; withRef?: string; going?: boolean } {
  const own = analyses.find((x) => x.alarm_id === a.id);
  if (own) return busy ? { own } : {};
  const other = analyses.find((x) => x.with_ids?.includes(a.id) || (!!a.ref && x.with?.includes(a.ref)));
  return { withRef: other?.ref ?? undefined, ...(busy && other && underWay(other) ? { going: true } : {}) };
}
