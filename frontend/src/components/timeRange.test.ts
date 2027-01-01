import { describe, expect, it } from "vitest";
import { bounds, parseAbs, parseRel } from "./timeRange";

describe("time range", () => {
  const now = new Date("2026-12-21T17:00:00Z");
  it("relative ranges end now", () => {
    expect(parseRel("rel:15m")).toEqual({ n: 15, unit: "m" });
    expect(bounds("rel:24h", now)).toEqual({ from: "2026-12-20T17:00:00.000Z" });
    expect(bounds("rel:7d", now).to).toBeUndefined();
  });
  it("all time has no bounds and junk is ignored", () => {
    expect(bounds("", now)).toEqual({});
    expect(bounds("rel:x", now)).toEqual({});
    expect(parseRel("rel:99999h")).toBeNull();
  });
  it("a year out of range is no date: ignored", () => {
    expect(bounds("abs:22026-01-01T00:00|", now)).toEqual({});
  });
  it("absolute ranges may be open on one side", () => {
    expect(parseAbs("abs:2026-12-21T08:00|")).toEqual({ from: "2026-12-21T08:00", to: "" });
    expect(bounds("abs:|2026-12-21T08:00:00Z", now)).toEqual({ from: undefined, to: "2026-12-21T08:00:00.000Z" });
  });
  it("yesterday ends where today starts", () => {
    const y = bounds("yesterday", now), d = bounds("today", now);
    expect(y.to).toBe(d.from);
  });
  it("days and typed times are of the user's time zone", () => {
    const night = new Date("2026-12-21T23:30:00.400Z"); // the 22nd, a Tuesday, in Rome; still the 21st in New York
    expect(bounds("today", night, "Europe/Rome").from).toBe("2026-12-21T23:00:00.000Z");
    expect(bounds("today", night, "America/New_York").from).toBe("2026-12-21T05:00:00.000Z");
    expect(bounds("week", night, "Europe/Rome").from).toBe("2026-12-20T23:00:00.000Z");
    expect(bounds("abs:2026-07-01T08:00|2026-12-21T08:00", night, "Europe/Rome")).toEqual({ from: "2026-07-01T06:00:00.000Z", to: "2026-12-21T07:00:00.000Z" });
  });
  it("yesterday has 23 hours when the clock changed", () => {
    const y = bounds("yesterday", new Date("2026-03-30T10:00:00Z"), "Europe/Rome");
    expect(y).toEqual({ from: "2026-03-28T23:00:00.000Z", to: "2026-03-29T22:00:00.000Z" });
  });
});
