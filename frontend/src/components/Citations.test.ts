import { describe, expect, it } from "vitest";
import { citationsOf } from "./Citations";

const source = (n: number, ...passages: string[]) => ({ n, document: "Playbook.pdf", passages });

describe("citationsOf", () => {
  it("joins the sources of the classification, the steps and the follow-ups", () => {
    const runs = [
      { steps: [{ data: { context: { citations: [source(1, "A")] } } }, { data: { citations: [source(1, "A", "B"), source(2, "C")] } }] },
      { steps: [{ data: {} }, { data: { citations: [source(3, "D")] } }] }];
    expect(citationsOf(runs).map((c) => [c.n, c.passages])).toEqual([[1, ["A", "B"]], [2, ["C"]], [3, ["D"]]]);
  });
  it("leaves out a source with nothing to show", () => {
    expect(citationsOf([{ steps: [{ data: { sources: ["[1] Old.pdf"] } }, { data: { citations: [source(2)] } }] }])).toEqual([]);
  });
});
