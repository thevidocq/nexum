import { expect, it } from "vitest";
import type { CaseAlarm } from "./api";
import { timeline, timelineWithCase } from "./chain";

const alarm = (id: string, title: string, hour: number, extra: Partial<CaseAlarm> = {}) => ({
  id, title, first_event_at: `2026-12-16T${String(hour).padStart(2, "0")}:00:00Z`, duplicate_of: null, ...extra } as CaseAlarm);
const ids = (alarms: CaseAlarm[]) => timeline({ alarms }).map((e) => e.map((a) => a.id));

it("puts the alarms in time order, without the duplicates", () => {
  expect(ids([alarm("4", "Travel", 9), alarm("1", "Travel", 1), alarm("2", "Binary", 3),
    alarm("3", "Travel", 2, { duplicate_of: { id: "1", ref: "#1" } })])).toEqual([["1"], ["2"], ["4"]]);
});

it("makes one entry of three or more in a row with the same title, not of two", () => {
  expect(ids([alarm("1", "Force", 1), alarm("2", "Force", 2), alarm("3", "Force", 3), alarm("4", "Travel", 4),
    alarm("5", "Force", 5), alarm("6", "Force", 6)])).toEqual([["1", "2", "3"], ["4"], ["5"], ["6"]]);
});

it("puts the case where it was created: alarms with later events come after it", () => {
  const order = (hour: number, alarms: CaseAlarm[]) => timelineWithCase({ alarms, created_at: `2026-12-16T${String(hour).padStart(2, "0")}:30:00Z` }).map((e) => e?.map((a) => a.id).join("+") ?? "case");
  const alarms = [alarm("3", "Travel", 5), alarm("1", "Force", 1), alarm("2", "Binary", 3)];
  expect(order(3, alarms)).toEqual(["1", "2", "case", "3"]);
  expect(order(0, alarms)).toEqual(["case", "1", "2", "3"]);
  expect(order(9, alarms)).toEqual(["1", "2", "3", "case"]);
  expect(order(3, [1, 2, 3, 4, 5, 6].map((h) => alarm(String(h), "Force", h)))).toEqual(["1+2+3", "case", "4+5+6"]); // a run stops at the case
});
