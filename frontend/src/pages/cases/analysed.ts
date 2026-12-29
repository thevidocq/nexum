import type { CaseAnalysis } from "../../api/types";
import type { CaseAlarm } from "./api";

type T = (key: string, opts?: Record<string, unknown>) => string;

/** The agent has given a verdict on the alarm. */
export function isAnalysed(a: Pick<CaseAlarm, "investigation">): boolean {
  const inv = a.investigation;
  return inv?.status === "succeeded" && inv.review_state !== "rejected" && inv.review_state !== "superseded";
}

/** Where the analysis of an alarm of the case is: its verdict, or why there is none. */
export function analysisText(a: Pick<CaseAlarm, "investigation">, t: T): string {
  const inv = a.investigation;
  if (!inv) return t("cases.not_analysed");
  if (inv.review_state === "rejected" || inv.review_state === "superseded") return t(`review.state_${inv.review_state}`);
  if (inv.status === "succeeded") return `${inv.outcome ? t(`outcome_short.${inv.outcome}`) : t("investigation.undetermined")} ${Math.round((inv.confidence ?? 0) * 100)}%`;
  if (inv.status === "failed") return t(inv.error_code === "stopped" ? "investigation.out_stopped" : "investigation.out_failed");
  return t(inv.status === "running" ? "investigation.out_running" : "investigation.out_queued");
}

/** The analysis of an alarm in the investigation of its case that is going on: its own, or that of the alarm it is assessed with. */
export function analysisGoing(a: Pick<CaseAlarm, "id" | "ref">, going: CaseAnalysis[]): { own?: CaseAnalysis; withRef?: string } {
  const own = going.find((x) => x.alarm_id === a.id);
  if (own) return { own };
  const other = a.ref ? going.find((x) => x.with?.includes(a.ref!)) : undefined;
  return { withRef: other?.ref ?? undefined };
}

/** How many alarms of the case are analysed while its investigation goes on, of those analysed before it: duplicates and
 *  those the investigation of the case itself assesses are not among them. */
export function analysedOf(alarms: Pick<CaseAlarm, "id" | "ref" | "investigation" | "duplicate_of">[], going: CaseAnalysis[]): { done: number; total: number } {
  let done = 0, total = 0;
  for (const a of alarms.filter((x) => !x.duplicate_of)) {
    const { own, withRef } = analysisGoing(a, going);
    const its = own ?? going.find((x) => withRef !== undefined && x.ref === withRef);
    if (!its && !isAnalysed(a)) continue;
    total += 1;
    if ((!own && isAnalysed(a)) || (its && its.status !== "queued" && its.status !== "running")) done += 1;
  }
  return { done, total };
}
