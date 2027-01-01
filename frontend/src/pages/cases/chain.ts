import type { CaseAlarm, CaseDetail } from "./api";

/** From this many on, alarms with the same title that follow one another are one line of the timeline. */
const TOGETHER = 3;

/** The case's alarms (duplicates aside) in time order; a run of the same title is one entry. */
export function timeline(kase: Pick<CaseDetail, "alarms">): CaseAlarm[][] {
  const runs: CaseAlarm[][] = [];
  for (const a of kase.alarms.filter((x) => !x.duplicate_of).sort((x, y) => Date.parse(x.first_event_at) - Date.parse(y.first_event_at))) {
    const last = runs[runs.length - 1];
    if (last?.[0].title === a.title) last.push(a); else runs.push([a]);
  }
  return runs.flatMap((run) => run.length >= TOGETHER ? [run] : run.map((a) => [a]));
}

/** The same, with a place for the case (`null`) where it was created, as on the analysis page: an alarm with later events comes
 *  after it, and a run of the same title stops there. */
export function timelineWithCase(kase: Pick<CaseDetail, "alarms" | "created_at">): (CaseAlarm[] | null)[] {
  const created = Date.parse(kase.created_at);
  const later = (a: CaseAlarm) => Date.parse(a.first_event_at) > created;
  return [...timeline({ alarms: kase.alarms.filter((a) => !later(a)) }), null, ...timeline({ alarms: kase.alarms.filter(later) })];
}

export function groupBy<T>(items: T[], key: (item: T) => string): Map<string, T[]> {
  const out = new Map<string, T[]>();
  for (const x of items) {
    const k = key(x), list = out.get(k);
    if (list) list.push(x); else out.set(k, [x]);
  }
  return out;
}
