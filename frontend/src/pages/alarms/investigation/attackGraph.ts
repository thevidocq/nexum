import type { AttackEvent } from "../../../api/types";

/** A column of the attack graph: an hour with its events, or a gap of hours without any. */
export type GraphColumn = { kind: "hour"; start: Date; events: AttackEvent[] } | { kind: "gap"; hours: number };

const HOUR = 3_600_000;

/** The events with a time, by hour in the viewer's time zone, oldest first; a run of empty hours is one gap. */
export function graphColumns(events: AttackEvent[]): GraphColumn[] {
  const timed = events.filter((e) => e.at).sort((a, b) => a.at!.localeCompare(b.at!));
  const hours = new Map<number, AttackEvent[]>();
  for (const e of timed) {
    const d = new Date(e.at!);
    d.setMinutes(0, 0, 0);
    hours.set(d.getTime(), [...(hours.get(d.getTime()) ?? []), e]);
  }
  const out: GraphColumn[] = [];
  let last: number | null = null;
  for (const [start, list] of hours) {
    if (last !== null && start - last > HOUR) out.push({ kind: "gap", hours: Math.round((start - last) / HOUR) - 1 });
    out.push({ kind: "hour", start: new Date(start), events: list });
    last = start;
  }
  return out;
}

/** The arrows, drawn by a fixed rule rather than by the AI: each event comes from the latest earlier event that shares
 *  an account, host, address or file with it. Ruled-out hypotheses have none. */
export function graphLinks(events: AttackEvent[]): [AttackEvent, AttackEvent][] {
  const timed = events.filter((e) => e.at && e.status !== "ruled_out").sort((a, b) => a.at!.localeCompare(b.at!));
  const key = (e: AttackEvent) => new Set(e.entities.map((x) => x.toLowerCase()));
  const out: [AttackEvent, AttackEvent][] = [];
  timed.forEach((e, i) => {
    const mine = key(e);
    const from = timed.slice(0, i).reverse().find((p) => p.at! < e.at! && [...key(p)].some((x) => mine.has(x)));
    if (from) out.push([from, e]);
  });
  return out;
}
