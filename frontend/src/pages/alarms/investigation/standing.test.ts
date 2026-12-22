import { describe, expect, it } from "vitest";
import type { Investigation } from "../../../api/types";
import { screeningParts, standingRun } from "./steps";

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
