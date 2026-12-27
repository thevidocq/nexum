import { describe, expect, it } from "vitest";
import type { JournalEntry } from "../../api/types";
import { together } from "./JournalTab";

const entry = (id: string, alarm: string | undefined, over: Partial<JournalEntry> = {}): JournalEntry => ({
  id, type: "assignment", body: "Ana took ownership", author_id: "u", author_label: "Ana", organization_visible: false,
  details: { event: "taken" }, created_at: "2026-12-27T10:00:00Z", alarm_id: alarm, alarm_ref: alarm, ...over });

describe("the timeline of a case", () => {
  it("shows one action on several alarms once, with their numbers in order", () => {
    const rows = together([entry("1", "#1002"), entry("2", "#999"), entry("3", "#1002", { body: "Checked", type: "note", details: null })]);
    expect(rows.map((r) => r.refs)).toEqual([["#999", "#1002"], ["#1002"]]);
  });
  it("leaves the timeline of one alarm as it is", () => {
    expect(together([entry("1", undefined), entry("2", undefined)]).map((r) => r.refs)).toEqual([[], []]);
  });
});
