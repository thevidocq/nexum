import { expect, it } from "vitest";
import { inTimeOrder } from "./order";

it("puts the analyses in the order of the alarms' events, those of alarms that left the case last", () => {
  const alarms = [{ id: "b", first_event_at: "2026-12-29T13:20:00Z" }, { id: "a", first_event_at: "2026-12-28T17:11:00Z" }];
  expect(inTimeOrder([{ alarm_id: "gone" }, { alarm_id: "b" }, { alarm_id: "a" }], alarms).map((x) => x.analysis.alarm_id)).toEqual(["a", "b", "gone"]);
});
