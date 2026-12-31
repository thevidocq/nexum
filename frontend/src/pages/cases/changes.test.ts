import { expect, it } from "vitest";
import type { Investigation } from "../../api/types";
import { changesOf, previousOf } from "./changes";

const link = (id: string, reason?: string) => ({ alarm_id: id, ref: `#${id}`, title: "", role: "", reason });
const run = (id: string, alarm: string, verdict: object | null, more: object = {}) =>
  ({ id, alarm_id: alarm, case_id: "k", status: "succeeded", result: verdict && { verdict }, ...more }) as unknown as Investigation;
const name = (id: string) => `#${id}`;

it("the analysis before is the latest of the case that gave a verdict", () => {
  const now = run("4", "1", {}), runs = [now, run("3", "1", null, { status: "failed" }), run("2", "1", {}, { case_id: null }), run("1", "1", {})];
  expect(previousOf(runs, now)?.id).toBe("1");
  expect(previousOf(runs, runs[3])).toBeUndefined();
});

it("says which alarms were added and removed, and why", () => {
  const before = run("1", "1", { outcome: null, severity: { to: "high" }, chain: { alarms: [link("2"), link("3"), link("4"), link("5")] } });
  const now = run("2", "1", { outcome: "true_positive_malicious", severity: { to: "critical" }, chain: { alarms: [link("2"), link("6", "Same account.")],
    assessed: ["2", "3", "6"], left_out: [{ alarm_id: "3", reason: "A planned scan." }], unproven: [{ ...link("4"), why: "Another host." }] } });
  const c = changesOf(before, now, name, () => true);
  expect(c.added).toEqual([{ id: "6", name: "#6", reason: "Same account.", unproven: false }]);
  // #5 was not given to the new verdict (confirmed or closed since): nobody took it out.
  expect(c.removed).toEqual([{ id: "3", name: "#3", reason: "A planned scan.", unproven: false }, { id: "4", name: "#4", reason: "Another host.", unproven: true }]);
  expect([c.main, c.outcome, c.severity]).toEqual([null, [null, "true_positive_malicious"], ["high", "critical"]]);
});

it("another main threat is neither added nor removed", () => {
  const before = run("1", "1", { outcome: null, chain: { alarms: [link("2")] } });
  const now = run("2", "2", { outcome: null, chain: { alarms: [link("1")], assessed: ["1"] } });
  expect(changesOf(before, now, name, () => true)).toEqual({ added: [], removed: [], main: ["#1", "#2"], outcome: null, severity: null });
});

it("an alarm of another case that is no longer linked is a difference, although the verdict was not given it", () => {
  const before = run("1", "1", { outcome: null, chain: { alarms: [link("2"), link("9")] } });
  const now = run("2", "1", { outcome: null, chain: { alarms: [link("2")], assessed: ["2"] } });
  expect(changesOf(before, now, name, (id) => id !== "9").removed).toEqual([{ id: "9", name: "#9", reason: null, unproven: false }]);
});
