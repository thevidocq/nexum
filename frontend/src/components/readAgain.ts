import type { QueryClient, QueryKey } from "@tanstack/react-query";

/** Everything that shows alarms and cases: the pages of one, and the lists with their counts. */
const SHOWN = ["alarm", "case", "investigations", "journal",
  "alarms", "alarm-counts", "alarm-severity-counts", "alarm-trend", "cases", "case-counts", "case-trend"];

/** After a change to an alarm or a case, or one refused because somebody else changed it: what shows them is read again. An
 *  approval, an investigation or a case that is merged change more than what they were asked on, so no action keeps a list
 *  of its own of what it touched. Only what is on screen is asked for at once. `wait`: what the action waits for, to stay
 *  pending until the page has the new versions. */
export function readAgain(qc: QueryClient, wait?: QueryKey): Promise<void> {
  const read = wait ? qc.invalidateQueries({ queryKey: wait }) : Promise.resolve();
  for (const key of SHOWN) {
    void qc.invalidateQueries({ queryKey: [key], predicate: wait ? (q) => !wait.every((k, i) => q.queryKey[i] === k) : undefined });
  }
  return read;
}
