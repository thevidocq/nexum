import { describe, expect, it } from "vitest";
import { shorten, textDiff } from "./textDiff";

describe("textDiff", () => {
  it("shows the words that changed", () => {
    expect(textDiff("Keep the confidence below 0.5.", "Keep the confidence under 0.5.")).toEqual([
      { kind: "same", text: "Keep the confidence " }, { kind: "removed", text: "below " },
      { kind: "added", text: "under " }, { kind: "same", text: "0.5." }]);
  });
  it("gives back both texts", () => {
    const a = "One two three.\n\nFour five six seven.";
    const b = "Zero one two.\n\nFour six, seven and eight.";
    const d = textDiff(a, b);
    expect(d.filter((p) => p.kind !== "added").map((p) => p.text).join("")).toBe(a);
    expect(d.filter((p) => p.kind !== "removed").map((p) => p.text).join("")).toBe(b);
  });
  it("has nothing to show for equal texts", () => {
    expect(textDiff("Same", "Same")).toEqual([{ kind: "same", text: "Same" }]);
    expect(shorten("x".repeat(1000), true, false).length).toBeLessThan(200);
  });
});
