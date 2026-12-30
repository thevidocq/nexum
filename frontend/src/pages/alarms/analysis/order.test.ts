import { expect, it } from "vitest";
import { inTimeOrder, withCase } from "./order";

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
