import type { CaseDetail } from "./api";

type T = (key: string, opts?: Record<string, unknown>) => string;

/** What reopening a closed case opens again: the alarms closed with its outcome; those closed as something else, or that
 *  repeat another, stay closed (backend/app/cases/actions.py). */
export function reopens(kase: Pick<CaseDetail, "alarms" | "outcome">) {
  const closed = kase.alarms.filter((a) => !a.duplicate_of && a.state === "closed");
  return { again: closed.filter((a) => a.outcome === kase.outcome), stay: closed.filter((a) => a.outcome !== kase.outcome) };
}

export function reopensText(kase: CaseDetail, t: T): string {
  const { again, stay } = reopens(kase);
  const refs = (of: typeof again) => of.map((a) => a.ref ?? a.title).join(", ");
  return [t("cases.reopens_alarms", { count: again.length, ref: kase.ref, refs: refs(again) }),
    ...(stay.length ? [t("cases.reopens_not", { refs: refs(stay) })] : [])].join(" ");
}
