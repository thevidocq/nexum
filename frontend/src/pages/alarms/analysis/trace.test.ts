import { describe, expect, it } from "vitest";
import { activeAt, askedBy, clock, currentAt, doneBy, isLost, ticks, timeline, tokensAt, partyOf, type Trace, type TraceExchange } from "./trace";

const at = (s: number) => new Date(Date.UTC(2026, 11, 24, 9) + s * 1000).toISOString();
const ex = (party: TraceExchange["party"], from: number, to: number | null, tokens = 0) => ({ party, started_at: at(from), ended_at: to === null ? null : at(to),
  status: "ok", seq: null, purpose: null, integration: null as string | null, detail: null, model: null, input_tokens: tokens, output_tokens: 0, error_code: null });
const trace: Trace = { now: at(60), started_at: at(0), finished_at: null, integrations: [], exchanges: [
  ex("alarm", 0, 5, 100), ex("model", 5, 12, 200), ex("source", 12, 20), ex("knowledge", 20, null), ex("model", 20, 30, 300)] };

describe("the timeline of an investigation", () => {
  const { exchanges: all } = timeline(trace);

  it("knows what is going on at a moment, more things at once included", () => {
    expect(activeAt(all, 25_000).map((e) => e.party)).toEqual(["knowledge", "model"]);
    expect(currentAt(all, 25_000)?.party).toBe("knowledge"); // someone the agent waits for, rather than its own work
    expect(currentAt(all, 15_000)?.party).toBe("source");
    expect(activeAt(all, 59_000).map((e) => e.party)).toEqual(["knowledge"]);
  });

  it("keeps each integration on its own", () => {
    const { exchanges } = timeline({ ...trace, exchanges: [{ ...ex("integration", 1, 2), integration: "vt" }, { ...ex("integration", 2, 5), integration: "jira" }] });
    expect(doneBy(exchanges, partyOf("vt"), 9000)).toEqual({ count: 1, ms: 1000 });
    expect(doneBy(exchanges, partyOf("jira"), 9000)).toEqual({ count: 1, ms: 3000 });
  });

  it("counts only what is over", () => {
    expect(doneBy(all, "model", 25_000)).toEqual({ count: 1, ms: 7000 });
    expect(tokensAt(all, 25_000)).toBe(300);
  });

  it("links a reply of the model to what it asked for", () => {
    expect(askedBy(all, all[1], 60_000).map((e) => e.party)).toEqual(["source"]);
  });

  it("tells what came to nothing, a refused query included", () => {
    expect(["ok", "failed", "refused", "held", "running"].map((status) => isLost({ ...all[0], status }))).toEqual([false, true, true, false, false]);
  });

  it("gives Nexum the time that is nobody else's", () => {
    const own = (t: Trace) => timeline(t).exchanges.filter((e) => e.party === "nexum").map((e) => [e.from, e.to]);
    expect(own(trace)).toEqual([]); // Mentis is still answering
    const exchanges = [ex("alarm", 2, 5), ex("model", 5.5, 12), ex("check", 40, 45)];
    expect(own({ ...trace, exchanges })).toEqual([[0, 2000], [12_000, 40_000], [45_000, null]]);
    expect(own({ ...trace, exchanges, finished_at: at(45.4) })).toEqual([[0, 2000], [12_000, 40_000]]);
  });

  it("has round marks", () => {
    expect(ticks(274_000, 10)).toEqual([0, 30_000, 60_000, 90_000, 120_000, 150_000, 180_000, 210_000, 240_000, 270_000]);
    expect(ticks(4_000, 10)).toEqual([0]);
    expect(clock(514_900)).toBe("08:34");
  });
});
