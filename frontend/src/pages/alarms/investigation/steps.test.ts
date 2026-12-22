import { describe, expect, it } from "vitest";
import type { Investigation } from "../../../api/types";
import { canAsk, evidenceByRow, questionsByRow, requestAnswer, screeningParts } from "./steps";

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

  it("shows a request whose run ended, or waits, before its first step", () => {
    const parts = screeningParts([run("a", [1, 2]), run("b", [], { status: "failed", question: "Failed sign-ins?", requested_label: "Ana" })]);
    expect(parts[1].request).toMatchObject({ seq: 0, data: { text: "Failed sign-ins?", by: "Ana", rejection: false } });
    expect(parts[1].offset).toBe(0);
  });
});

describe("evidenceByRow", () => {
  const rows = [3, 4].map((seq) => ({ step: { seq, kind: "query", status: "ok", version: 1, created_at: "", data: {} }, reason: null })) as never;
  it("puts each finding on the steps it rests on", () => {
    const run = { result: { verdict: { evidence: [{ n: 1, finding: "a", steps: [3] }, { n: 2, finding: "b", steps: [3, 4] }] } } } as unknown as Investigation;
    const m = evidenceByRow(run, rows);
    expect(m.get(3)?.map((e) => e.n)).toEqual([1, 2]);
    expect(m.get(4)?.map((e) => e.n)).toEqual([2]);
  });
  it("has none without a verdict", () => {
    expect(evidenceByRow({ result: null } as unknown as Investigation, rows).size).toBe(0);
  });
});

describe("requestAnswer", () => {
  const run = { result: { verdict: { questions: [
    { question: "Q from classification", source: "classification", status: "confirmed", steps: [] },
    { question: "Was it a VPN?", source: "analyst", by: "Ada", status: "ruled_out", answer: "No.", steps: [] },
  ] } } } as unknown as Investigation;
  it("finds the analyst's question by its text, with its number", () => {
    expect(requestAnswer(run, " Was it a VPN? ")).toEqual({ n: 2, status: "ruled_out", answer: "No." });
  });
  it("ignores a classification question with the same text", () => {
    expect(requestAnswer(run, "Q from classification")).toBeNull();
  });
});

describe("canAsk", () => {
  const run = (id: string, status: string, kinds: string[]) => ({ id, investigation_id: "a", status,
    steps: kinds.map((kind, i) => ({ seq: i + 1, kind, status: "ok", data: {} })) }) as unknown as Investigation;
  it("stays after a failed follow-up, and needs a classification to build on", () => {
    expect(canAsk([run("b", "failed", []), run("a", "succeeded", ["triage", "query"])])).toBe(true);
    expect(canAsk([run("a", "failed", [])])).toBe(false);
    expect(canAsk([])).toBe(false);
  });
});
