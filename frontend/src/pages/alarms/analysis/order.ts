import type { CaseAnalysis } from "../../../api/types";
import type { CaseAlarm } from "../../cases/api";

/** The analyses with the alarm each is about, in the order of the alarms' events; those of alarms no longer in the case last. */
export function inTimeOrder<A extends { alarm_id: string }, B extends Pick<CaseAlarm, "id" | "first_event_at">>(analyses: A[], alarms: B[]): { analysis: A; alarm?: B }[] {
  const of = new Map(alarms.map((a) => [a.id, a]));
  const at = (x: { alarm?: B }) => x.alarm ? Date.parse(x.alarm.first_event_at) : Infinity;
  return analyses.map((analysis) => ({ analysis, alarm: of.get(analysis.alarm_id) })).sort((a, b) => (at(a) === at(b) ? 0 : at(a) - at(b)));
}

/** The alarms of the case that no analysis of the run is about or stands for: they are listed too, with why. */
export function notAnalysed(alarms: CaseAlarm[], analyses: Pick<CaseAnalysis, "run_id" | "alarm_id" | "with" | "with_ids">[]): CaseAlarm[] {
  const made = analyses.filter((a) => a.run_id !== null);
  const ids = new Set(made.flatMap((a) => [a.alarm_id, ...(a.with_ids ?? [])]));
  const refs = new Set(made.flatMap((a) => a.with ?? []));
  return alarms.filter((a) => !a.duplicate_of && !ids.has(a.id) && !refs.has(a.ref ?? a.title));
}

/** Whether the case's investigation assesses the alarm itself, with no analysis of its own. */
export function byTheCase(alarm: Pick<CaseAlarm, "id">, analyses: Pick<CaseAnalysis, "run_id" | "alarm_id" | "with_ids">[]): boolean {
  return analyses.some((a) => a.run_id === null && (a.alarm_id === alarm.id || !!a.with_ids?.includes(alarm.id)));
}

/** The alarms of the case that the analysis of another one stands for, with that analysis: each has its own line too. */
export function assessedWithAnother<A extends Pick<CaseAnalysis, "alarm_id" | "with" | "with_ids">>(alarms: CaseAlarm[], analyses: A[]): { alarm: CaseAlarm; by: A }[] {
  return alarms.flatMap((alarm) => {
    if (alarm.duplicate_of || analyses.some((x) => x.alarm_id === alarm.id)) return [];
    const by = analyses.find((x) => x.with_ids?.includes(alarm.id) || (!!alarm.ref && x.with?.includes(alarm.ref)));
    return by ? [{ alarm, by }] : [];
  });
}

/** The same, with a place for the case (`null`) where it was created: after the alarms whose events came before. */
export function withCase<A extends { alarm_id: string }, B extends Pick<CaseAlarm, "id" | "first_event_at">>(analyses: A[], alarms: B[], created: string): ({ analysis: A; alarm?: B } | null)[] {
  const lines = inTimeOrder(analyses, alarms);
  const next = lines.findIndex((x) => !x.alarm || Date.parse(x.alarm.first_event_at) > Date.parse(created));
  const at = next < 0 ? lines.length : next;
  return [...lines.slice(0, at), null, ...lines.slice(at)];
}
