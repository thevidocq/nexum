/** Who the agent talks to in an investigation (the server's app/investigation/trace.py). `alarm`: its classification. */
export type Party = "alarm" | "model" | "check" | "source" | "integration" | "related" | "knowledge";

export interface TraceExchange {
  party: Party;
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

export interface Trace { now: string; started_at: string | null; finished_at: string | null; exchanges: TraceExchange[] }

/** An exchange with its times in milliseconds from the start of the investigation; `id`: its place in the order. */
export interface Exchange extends TraceExchange { id: number; from: number; to: number | null }

export interface Timeline { exchanges: Exchange[]; start: number }

export function timeline(trace: Trace): Timeline {
  const times = trace.exchanges.map((e) => Date.parse(e.started_at));
  const start = Math.min(...times, Date.parse(trace.started_at ?? trace.now));
  return { start, exchanges: trace.exchanges.map((e, id) => ({ ...e, id, from: Date.parse(e.started_at) - start,
    to: e.ended_at ? Date.parse(e.ended_at) - start : null })) };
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
  return active.filter((e) => e.party !== "model").at(-1) ?? active.at(-1) ?? begunAt(all, t).at(-1);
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
  return begunAt(all, t).filter((x) => x.party !== "model" && x.party !== "alarm" && x.from >= (e.to ?? Infinity)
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
