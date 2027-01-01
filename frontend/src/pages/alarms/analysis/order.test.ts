import { expect, it } from "vitest";
import type { CaseAlarm } from "../../cases/api";
import { assessedWithAnother, byTheCase, inTimeOrder, notAnalysed, withCase } from "./order";

it("puts the analyses in the order of the alarms' events, those of alarms that left the case last", () => {
  const alarms = [{ id: "b", first_event_at: "2026-12-29T13:20:00Z" }, { id: "a", first_event_at: "2026-12-28T17:11:00Z" }];
  expect(inTimeOrder([{ alarm_id: "gone" }, { alarm_id: "b" }, { alarm_id: "a" }], alarms).map((x) => x.analysis.alarm_id)).toEqual(["a", "b", "gone"]);
});

it("puts the case where it was created", () => {
  const alarms = [{ id: "a", first_event_at: "2026-12-26T06:31:00Z" }, { id: "b", first_event_at: "2026-12-27T03:02:00Z" }];
  const order = (created: string) => withCase([{ alarm_id: "b" }, { alarm_id: "a" }], alarms, created).map((x) => x?.analysis.alarm_id ?? "case");
  expect(order("2026-12-26T16:22:00Z")).toEqual(["a", "case", "b"]);
  expect(order("2026-12-26T06:00:00Z")).toEqual(["case", "a", "b"]);
  expect(order("2026-12-28T00:00:00Z")).toEqual(["a", "b", "case"]);
});

it("finds the alarms of the case that no analysis is about", () => {
  const alarm = (id: string, more = {}) => ({ id, ref: `#${id}`, title: id, duplicate_of: null, ...more }) as unknown as CaseAlarm;
  const alarms = [alarm("1"), alarm("2"), alarm("3"), alarm("4"), alarm("5"), alarm("6", { duplicate_of: { id: "1", ref: "#1" } })];
  const made = [{ run_id: "r", alarm_id: "1", with: ["#2"] }, { run_id: "s", alarm_id: "9", with_ids: ["3"] }, { run_id: null, alarm_id: "4" }];
  expect(notAnalysed(alarms, made).map((a) => a.id)).toEqual(["4", "5"]);
});

it("gives a line to every alarm that the analysis of another one stands for", () => {
  const alarm = (id: string, more = {}) => ({ id, ref: `#${id}`, title: id, duplicate_of: null, ...more }) as unknown as CaseAlarm;
  const alarms = [alarm("1"), alarm("2"), alarm("3"), alarm("4"), alarm("5", { duplicate_of: { id: "1", ref: "#1" } })];
  const made = [{ alarm_id: "1", with: ["#2", "#5"] }, { alarm_id: "9", with_ids: ["3"] }];
  expect(assessedWithAnother(alarms, made).map((x) => [x.alarm.id, x.by.alarm_id])).toEqual([["2", "1"], ["3", "9"]]);
});

it("tells the alarms that the case's investigation assesses itself from those nobody analysed", () => {
  const made = [{ run_id: null, alarm_id: "1", with_ids: ["2"] }, { run_id: "r", alarm_id: "3", with_ids: ["4"] }];
  expect(["1", "2", "3", "4", "5"].map((id) => byTheCase({ id }, made))).toEqual([true, true, false, false, false]);
});
