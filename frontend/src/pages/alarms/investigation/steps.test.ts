import { describe, expect, it } from "vitest";
import type { Investigation } from "../../../api/types";
import { questionsByRow } from "./steps";

// A failed or stopped run keeps what it did (`result: { steps }`) but has no verdict.
describe("questionsByRow", () => {
  it("has no questions for a run that ended without a verdict", () => {
    const run = { result: { steps: [] } } as unknown as Investigation;
    expect(questionsByRow(run, []).size).toBe(0);
  });
});
