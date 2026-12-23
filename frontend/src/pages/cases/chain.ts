import type { CaseAlarm, CaseDetail } from "./api";

/** A phase of the attack: its alarms, those with the same title together, in time order. */
export interface Phase {
  tactic: string;
  alarms: CaseAlarm[];
  groups: { title: string; alarms: CaseAlarm[] }[];
}

/** The case's alarms (duplicates aside) by phase. An alarm is in one phase only, its first tactic's, so it is counted
 *  once; `elsewhere`: the tactics that are no alarm's first one, with the alarms that have them. */
export function phases(kase: CaseDetail): { phases: Phase[]; elsewhere: { tactic: string; alarms: CaseAlarm[] }[] } {
  const chain = kase.alarms.filter((a) => !a.duplicate_of)
    .sort((a, b) => Date.parse(a.first_event_at) - Date.parse(b.first_event_at));
  const by = groupBy(chain, (a) => a.mitre_tactics[0] ?? "");
  const elsewhere = kase.tactics.filter((x) => !by.has(x))
    .map((tactic) => ({ tactic, alarms: chain.filter((a) => a.mitre_tactics.includes(tactic)) })).filter((x) => x.alarms.length > 0);
  return {
    phases: [...by].map(([tactic, alarms]) => ({ tactic, alarms,
      groups: [...groupBy(alarms, (a) => a.title)].map(([title, same]) => ({ title, alarms: same })) })),
    elsewhere,
  };
}

/** The alarms the analyst still has to decide: the lead is not one of them. */
export const toVerify = (alarms: CaseAlarm[], leadId: string | null) =>
  alarms.filter((a) => a.case_status === "to_verify" && a.id !== leadId).length;

export function groupBy<T>(items: T[], key: (item: T) => string): Map<string, T[]> {
  const out = new Map<string, T[]>();
  for (const x of items) {
    const k = key(x), list = out.get(k);
    if (list) list.push(x); else out.set(k, [x]);
  }
  return out;
}
