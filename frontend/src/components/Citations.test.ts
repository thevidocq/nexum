import { describe, expect, it } from "vitest";
import { citationsOf } from "./Citations";
import { withSources } from "./Markdown";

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

describe("withSources", () => {
  const cite = (...n: number[]) => n.map((x) => `[${x}](#cite-${x})`).join("");
  it("every source opens, also when several are together or a colon follows", () => {
    expect(withSources("hosts [1][2][3]. As [1] [4]; per [5]: isolate, **[6]**")).toBe(
      `hosts ${cite(1, 2, 3)}. As ${cite(1)} ${cite(4)}; per ${cite(5)}: isolate, **${cite(6)}**`);
  });
  it("links stay links", () => {
    for (const link of ["[1](https://a.test)", "[1][note]", "[1]: https://a.test"]) expect(withSources(link)).toBe(link);
  });
});
