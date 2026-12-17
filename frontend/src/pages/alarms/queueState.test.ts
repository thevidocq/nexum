import { describe, expect, it } from "vitest";
import { alarmQueueUrl } from "./queueState";

describe("alarmQueueUrl", () => {
  it("opens the Open view when nothing is saved", () => {
    expect(alarmQueueUrl(null, true)).toBe("/alarms");
  });
  it("restores the saved view, sort and filters", () => {
    expect(alarmQueueUrl({ view: "mine", sort: "newest", severity: ["high", "critical"], organization_id: "o1",
      connector_id: null }, false)).toBe("/alarms?view=mine&sort=newest&severity=high&severity=critical&organization_id=o1");
  });
  it("drops an AI view for a user without AI use", () => {
    const s = { view: "awaiting" as const, sort: "priority" as const, severity: [], organization_id: null, connector_id: null };
    expect(alarmQueueUrl(s, false)).toBe("/alarms");
    expect(alarmQueueUrl(s, true)).toBe("/alarms?view=awaiting");
  });
});
