import { expect, it } from "vitest";
import type { CaseDetail } from "../api";
import { around, relationsOf, shortLabel } from "./graph";
import { layout } from "./layout";

const alarm = (id: string, more = {}) => ({ id, ref: `#${id}`, title: `Alarm ${id}`, severity: "high", duplicate_of: null, ...more });
const entity = (type: string, value: string, ...alarms: string[]) => ({ type, value, alarms, duplicates: [] });
const kase = {
  main_alarm_id: "1",
  alarms: [alarm("1"), alarm("2"), alarm("3", { duplicate_of: { id: "1", ref: "#1" } })],
  entities: [entity("account", "e.russo@osl.it", "1", "2"), entity("host", "OSL-DC01.osl.local", "2"), entity("dnsresolution", "bad.top", "2"),
    { ...entity("ip", "10.0.0.1"), duplicates: ["3"] }],
  same_attack: [{ case_id: "c", ref: "CASE-2", name: null, subjects: ["e.russo", "OSL-DC01"], version: 1, alarms: [] }],
  merge_proposals: [{ id: "p", case_id: "d", ref: "CASE-3", title: "", name: null, subjects: ["x"], version: 1, alarm_ref: "#2", created_at: "" }],
} as unknown as CaseDetail;

it("ties the alarms to their entities and the linked cases to what is in common", () => {
  const g = relationsOf(kase);
  expect(g.nodes.map((n) => [n.kind, n.label])).toEqual([["alarm", "#1"], ["alarm", "#2"], ["account", "e.russo"], ["host", "OSL-DC01"], ["indicator", "bad.top"],
    ["case", "CASE-2"], ["case", "CASE-3"]]); // neither the duplicate nor what only it has
  expect([...around(g, "account:e.russo@osl.it")].sort()).toEqual(["1", "2", "account:e.russo@osl.it", "case:c"]);
  expect(g.edges.filter((e) => e.from === "case:d")).toEqual([{ from: "case:d", to: "2", dashed: true }]); // nothing in common: the alarm that found it
});

it("shortens names as the cases do, never an address", () => {
  expect([shortLabel("account", "CORP\\ada"), shortLabel("host", "srv.osl.local"), shortLabel("host", "10.20.0.14"), shortLabel("indicator", "a.b.top")])
    .toEqual(["ada", "srv", "10.20.0.14", "a.b.top"]);
});

it("places every node in the box, apart from the others, always in the same way", () => {
  const g = relationsOf(kase);
  for (const tall of [true, false]) {
    const { at, box } = layout(g, tall);
    const all = Object.values(at);
    expect(all).toHaveLength(g.nodes.length);
    for (const p of all) expect(p.x > box.x && p.x < box.x + box.width && p.y > box.y && p.y < box.y + box.height).toBe(true);
    for (const [i, a] of all.entries()) for (const b of all.slice(i + 1)) expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(50);
    expect(layout(g, tall)).toEqual({ at, box });
  }
});
