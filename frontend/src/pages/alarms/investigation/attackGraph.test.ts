import { describe, expect, it } from "vitest";
import type { AttackEvent } from "../../../api/types";
import { graphColumns, graphLinks } from "./attackGraph";

const ev = (title: string, at: string | null, entities: string[], status: AttackEvent["status"] = "confirmed") =>
  ({ title, at, entities, status, steps: [1], tactic: null }) as AttackEvent;

describe("attack graph", () => {
  const a = ev("a", "2026-12-12T10:03:00Z", ["g.marino", "1.2.3.4"]);
  const b = ev("b", "2026-12-12T10:09:00Z", ["G.MARINO", "PC1"]);
  const c = ev("c", "2026-12-12T14:31:00Z", ["PC1"]);
  const d = ev("d", "2026-12-12T15:00:00Z", ["other"]);
  const x = ev("x", null, ["1.2.3.4"], "ruled_out");

  it("puts events by hour, a run of empty hours as one gap", () => {
    const cols = graphColumns([c, a, b, d, x]);
    expect(cols.map((k) => (k.kind === "gap" ? `gap${k.hours}` : k.events.map((e) => e.title).join("")))).toEqual(
      ["ab", "gap3", "c", "d"]);
  });

  it("links each event from the latest earlier one sharing an entity", () => {
    const e = ev("e", "2026-12-12T10:15:00Z", ["PC1", "9.9.9.9"]);
    const f = ev("f", "2026-12-12T16:00:00Z", ["g.marino"]);
    expect(graphLinks([a, b, e, c, d, f, x]).map(([p, q]) => p.title + q.title)).toEqual(["ab", "be", "ec", "bf"]);
  });
});
