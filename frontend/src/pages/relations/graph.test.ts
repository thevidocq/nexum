import { expect, it } from "vitest";
import type { CaseDetail } from "../cases/api";
import { relationsOfAlarm } from "./alarmGraph";
import { around, relationsOf, shortLabel } from "./graph";
import { layout, tangle } from "./layout";

const alarm = (id: string, more = {}) => ({ id, ref: `#${id}`, title: `Alarm ${id}`, severity: "high", duplicate_of: null, ...more });
const entity = (type: string, value: string, ...alarms: string[]) => ({ type, value, alarms, duplicates: [] });
const kase = {
  id: "own",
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

it("opens a linked case into its alarms, with what ties them to those already there or to each other", () => {
  const c = { id: "c", alarms: [alarm("7"), alarm("8"), alarm("1")], entities: [entity("account", "E.Russo@osl.it", "7"), entity("host", "OSL-PACS01", "7", "8"), entity("ip", "1.2.3.4", "8")] } as unknown as CaseDetail;
  const g = relationsOf(kase, [c]);
  expect(g.nodes.filter((n) => n.kind === "alarm").map((n) => n.id)).toEqual(["1", "2", "7", "8"]); // once, also when it is in both
  expect(g.nodes.find((n) => n.id === "case:c")?.open).toBe(true);
  expect([...around(g, "case:c")].sort()).toEqual(["7", "8", "account:e.russo@osl.it", "case:c", "host:osl-dc01.osl.local"]);
  expect([...around(g, "7")].sort()).toEqual(["7", "account:e.russo@osl.it", "case:c", "host:osl-pacs01"]);
  expect(g.nodes.some((n) => n.label === "1.2.3.4")).toBe(false); // it ties nothing
  const { at } = layout(g, true);
  const all = Object.values(at);
  for (const [i, a] of all.entries()) for (const b of all.slice(i + 1)) expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(50);
});

it("shortens names as the cases do, never an address", () => {
  expect([shortLabel("account", "CORP\\ada"), shortLabel("host", "srv.osl.local"), shortLabel("host", "10.20.0.14"), shortLabel("indicator", "a.b.top")])
    .toEqual(["ada", "srv", "10.20.0.14", "a.b.top"]);
});

it("counts the lines that cross and those over a node that they do not tie", () => {
  const edges = [{ from: "a", to: "b" }, { from: "c", to: "d" }];
  const nodes = (d: number) => [{ id: "a", x: 0, y: 0 }, { id: "b", x: 200, y: 0 }, { id: "c", x: 100, y: -100 }, { id: "d", x: 100, y: d }];
  expect([nodes(100), nodes(-50), nodes(-10)].map((n) => tangle({ nodes: [], edges }, n))).toEqual([1, 0, 2]);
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

it("ties an alarm to the others through its entities, each alarm once", () => {
  const own = { id: "1", external_ref: "#1", title: "Own", severity: "high" as const };
  const ana = { type: "account", value: "e.russo@osl.it" }, ip = { type: "ip", value: "1.2.3.4" };
  const relations = { days: 30, entities: [{ ...ana, alarms: 2 }, { ...ip, alarms: 1 }, { type: "host", value: "WS-1", alarms: 0 }] };
  const other = (id: string, ...shared: (typeof ana)[]) => ({ id, ref: `#${id}`, title: id, severity: "low" as const, state: "new", first_event_at: "", case: null, shared });
  expect(relationsOfAlarm(own, relations).nodes.map((n) => [n.label, n.count])).toEqual([["#1", undefined], ["e.russo", 2], ["1.2.3.4", 1], ["WS-1", 0]]);
  const g = relationsOfAlarm(own, relations, { "account:e.russo@osl.it": { total: 2, items: [other("2", ana, ip), other("3", ana)] }, "ip:1.2.3.4": { total: 1, items: [other("2", ana, ip)] } });
  expect(g.nodes.filter((n) => n.kind === "alarm").map((n) => n.id)).toEqual(["1", "2", "3"]);
  expect([...around(g, "2")].sort()).toEqual(["2", "account:e.russo@osl.it", "ip:1.2.3.4"]);
});
