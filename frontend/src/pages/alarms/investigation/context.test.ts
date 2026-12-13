import { describe, expect, it } from "vitest";
import { contextOf, stepRanges } from "./context";

describe("context window", () => {
  it("reads the steps shortened, sorted, and only when it mattered", () => {
    expect(contextOf({ context: { shortened: [5, 3, 4], cut: false, window: 24576 } }))
      .toEqual({ shortened: [3, 4, 5], cut: false, window: 24576 });
    expect(contextOf({ context: { shortened: [], cut: true, window: 8192 } })?.cut).toBe(true);
    expect(contextOf({ context: null })).toBeNull();
    expect(contextOf({ context: { shortened: [], cut: false, window: 8192 } })).toBeNull();
    expect(contextOf(null)).toBeNull();
  });

  it("writes step numbers as ranges", () => {
    expect(stepRanges([3, 4, 5, 6, 7, 8])).toBe("3–8");
    expect(stepRanges([3, 4, 5, 8])).toBe("3–5, 8");
    expect(stepRanges([2])).toBe("2");
  });
});
