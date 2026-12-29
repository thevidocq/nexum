import type { CaseAlarm } from "../../cases/api";

/** The analyses with the alarm each is about, in the order of the alarms' events; those of alarms no longer in the case last. */
export function inTimeOrder<A extends { alarm_id: string }, B extends Pick<CaseAlarm, "id" | "first_event_at">>(analyses: A[], alarms: B[]): { analysis: A; alarm?: B }[] {
  const of = new Map(alarms.map((a) => [a.id, a]));
  const at = (x: { alarm?: B }) => x.alarm ? Date.parse(x.alarm.first_event_at) : Infinity;
  return analyses.map((analysis) => ({ analysis, alarm: of.get(analysis.alarm_id) })).sort((a, b) => (at(a) === at(b) ? 0 : at(a) - at(b)));
}
