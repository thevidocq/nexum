/** Who the agent talks to in an investigation (the server's app/investigation/trace.py). `alarm`: its classification;
 *  `nexum`: Nexum's own work, the time that is nobody else's. */
type Fixed = "nexum" | "alarm" | "model" | "check" | "source" | "related" | "knowledge";
/** Each integration is a party of its own, by its name. */
export type Party = Fixed | `integration:${string}`;

export interface TraceExchange {
  party: Fixed | "integration";
  integration: string | null;
  started_at: string;
  ended_at: string | null;
  status: string;
  seq: number | null;
  purpose: string | null;
  detail: string | null;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  error_code: string | null;
}

export interface Trace { now: string; started_at: string | null; finished_at: string | null; exchanges: TraceExchange[];
  integrations: Reachable[] }

/** An integration the agent can ask. */
export interface Reachable { name: string; product: string; type: string }

export const partyOf = (name: string): Party => `integration:${name}`

/** An exchange with its times in milliseconds from the start of the investigation; `id`: its place in the order. */
export interface Exchange extends Omit<TraceExchange, "party"> { party: Party; id: number; from: number; to: number | null }

export interface Timeline { exchanges: Exchange[]; start: number }

export function timeline(trace: Trace): Timeline {
  const times = trace.exchanges.map((e) => Date.parse(e.started_at));
  const start = Math.min(...times, Date.parse(trace.started_at ?? trace.now));
  const exchanges = trace.exchanges.map((e, id): Exchange => ({ ...e, id, party: e.party === "integration" ? partyOf(e.integration ?? "") : e.party, from: Date.parse(e.started_at) - start,
    to: e.ended_at ? Date.parse(e.ended_at) - start : null }));
  const until = Date.parse(trace.finished_at ?? trace.now) - start;
  return { start, exchanges: [...exchanges, ...ownWork(exchanges, start, until, !trace.finished_at)].sort((a, b) => a.from - b.from) };
}

const OWN_MS = 1000; // shorter than this, the time between two exchanges is not shown

/** The time no exchange covers: Nexum prepares what the next one needs. The last is open while the investigation runs. */
function ownWork(exchanges: Exchange[], start: number, until: number, running: boolean): Exchange[] {
  const out: Exchange[] = [];
  const add = (from: number, to: number, open: boolean) => {
    if (to - from < OWN_MS) return;
    out.push({ id: exchanges.length + out.length, party: "nexum", from, to: open ? null : to, status: open ? "running" : "ok",
      started_at: new Date(start + from).toISOString(), ended_at: open ? null : new Date(start + to).toISOString(),
      seq: null, purpose: null, integration: null, detail: null, model: null, input_tokens: 0, output_tokens: 0, error_code: null });
  };
  let covered = 0;
  for (const e of [...exchanges].sort((a, b) => a.from - b.from)) {
    add(covered, e.from, false);
    covered = Math.max(covered, e.to ?? Infinity);
  }
  add(covered, until, running);
  return out;
}

/** Those that had begun at a moment. */
export const begunAt = (all: Exchange[], t: number) => all.filter((e) => e.from <= t);

export const isOver = (e: Exchange, t: number) => e.to !== null && e.to <= t;

/** Whether it came to nothing: an error, or a query the rules refused. */
export const isLost = (e: Exchange) => e.status === "failed" || e.status === "refused";

/** Those going on at a moment: more than one, since Mentis answers while the model goes on. */
export const activeAt = (all: Exchange[], t: number) => all.filter((e) => e.from <= t && !isOver(e, t));

/** The exchange to show when none is chosen: the latest one going on with someone, else the latest. */
export function currentAt(all: Exchange[], t: number): Exchange | undefined {
  const active = activeAt(all, t);
  return active.filter((e) => e.party !== "model").at(-1) ?? active.at(-1)
    ?? begunAt(all, t).filter((e) => e.party !== "nexum").at(-1);
}

/** What a party did until a moment: its exchanges that are over and the time they took. */
export function doneBy(all: Exchange[], party: Party, t: number): { count: number; ms: number } {
  const done = all.filter((e) => e.party === party && isOver(e, t));
  return { count: done.length, ms: done.reduce((n, e) => n + (e.to! - e.from), 0) };
}

export function tokensAt(all: Exchange[], t: number): number {
  return all.filter((e) => isOver(e, t)).reduce((n, e) => n + e.input_tokens + e.output_tokens, 0);
}

/** What the model asked for with a reply: the exchanges that follow it, up to its next reply. */
export function askedBy(all: Exchange[], e: Exchange, t: number): Exchange[] {
  const next = all.find((x) => x.party === "model" && x.from > e.from);
  return begunAt(all, t).filter((x) => !["model", "alarm", "nexum"].includes(x.party) && x.from >= (e.to ?? Infinity)
    && (!next || x.from < next.from));
}

/** Round marks for a time axis of `total` milliseconds, at most `most` of them. */
export function ticks(total: number, most: number): number[] {
  const step = [5, 10, 15, 30, 60, 120, 300, 600, 1200, 1800, 3600].map((s) => s * 1000).find((s) => total / s <= most) ?? 7_200_000;
  return Array.from({ length: Math.floor(total / step) + 1 }, (_, i) => i * step);
}

export function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}
