import { describe, expect, it } from "vitest";
import type { Investigation } from "../../../api/types";
import { questionsByRow, screeningParts } from "./steps";

// A failed or stopped run keeps what it did (`result: { steps }`) but has no verdict.
describe("questionsByRow", () => {
  it("has no questions for a run that ended without a verdict", () => {
    const run = { result: { steps: [] } } as unknown as Investigation;
    expect(questionsByRow(run, []).size).toBe(0);
  });
});

describe("screeningParts", () => {
  const step = (seq: number, kind = "query") => ({ seq, kind, status: "ok", version: 1, created_at: "", data: { stage: "screening" } });
  const run = (id: string, seqs: number[], extra: object = {}) =>
    ({ id, investigation_id: "a", steps: seqs.map((n, i) => step(n, i === 0 && id !== "a" ? "request" : "query")), result: null, ...extra }) as unknown as Investigation;

  it("keeps the numbers of an investigation that numbers its steps across runs", () => {
    const parts = screeningParts([run("a", [1, 2, 3], { result: { verdict: { outcome: "benign", confidence: 0.9 } } }), run("b", [4, 5])]);
    expect(parts.map((p) => p.offset)).toEqual([0, 0]);
    expect(parts[1].request?.seq).toBe(4);
    expect(parts[1].before?.outcome).toBe("benign");
  });

  it("renumbers a follow-up from before numbers ran across the investigation", () => {
    const parts = screeningParts([run("a", [1, 2, 3]), run("b", [1, 2])]);
    expect(parts[1].offset).toBe(3);
  });
});
