import { describe, expect, it } from "vitest";
import type { Investigation } from "../../../api/types";
import { investigationNumber, screeningParts, standingRun } from "./steps";

const run = (id: string, over: object) => ({ id, investigation_id: "a", question: null, status: "succeeded", steps: [], created_at: "2026-12-22T10:00:00Z",
  requested_label: "Anna", ...over }) as unknown as Investigation;
const first = run("a", { result: { verdict: { outcome: "true_positive_malicious" } } });
const lost = run("b", { question: "Failed sign-ins?", status: "failed", error_code: "ai_limit_hourly" });

describe("a follow-up that failed", () => {
  it("leaves the verdict before it standing", () => {
    expect(standingRun([lost, first])?.id).toBe("a");
    expect(standingRun([run("c", { ...lost, id: "c" }), lost, first])?.id).toBe("a");
  });
  it("stands itself when there is no verdict, and while it runs", () => {
    expect(standingRun([lost, run("a", { status: "failed" })])?.id).toBe("b");
    expect(standingRun([run("b", { question: "x", status: "running" }), first])?.id).toBe("b");
  });
  it("shows its request even without steps", () => {
    const part = screeningParts([first, lost])[1];
    expect(part.request).toMatchObject({ seq: null, data: { text: "Failed sign-ins?", by: "Anna" } });
  });
});

describe("the number of an investigation", () => {
  const second = run("c", { investigation_id: "c" });
  it("counts from the first, follow-ups aside", () => {
    expect(investigationNumber([second, lost, first], "a")).toBe(1);
    expect(investigationNumber([second, lost, first], "c")).toBe(2);
  });
  it("leaves out the alarm's own analysis made for its case", () => {
    const ofCase = run("d", { investigation_id: "d", analyses: [{ run_id: "c" }] });
    expect(investigationNumber([ofCase, second, first], "d")).toBe(2);
    expect(investigationNumber([ofCase, second, first], "c")).toBeNull();
    const kept = run("d", { investigation_id: "d", analyses: [{ run_id: "c", kept: true }] });
    expect(investigationNumber([kept, second, first], "c")).toBe(2); // made before the case, not for it
  });
});
