import { afterEach, describe, expect, it } from "vitest";
import { formatDateTime, setLanguage, setTimeFormat, timeZone } from "./index";

describe("dates and times", () => {
  afterEach(() => { setTimeFormat("auto", "24h"); setLanguage("en"); });
  const at = "2026-12-29T09:06:40Z";

  it("are in full, in the user's time zone and clock, the same in both languages", () => {
    for (const lang of ["it", "en"]) {
      setLanguage(lang);
      setTimeFormat("Europe/Rome", "24h");
      expect(formatDateTime(at)).toBe("29/12/26, 10:06:40");
      setTimeFormat("America/New_York", "12h");
      expect(formatDateTime(at)).toMatch(/^29\/12\/26, 04:06:40\sAM$/);
      expect(formatDateTime("2026-12-29T17:30:00Z")).toMatch(/12:30:00\sPM$/);
    }
  });
  it("midnight is 00 on the 24-hour clock", () => {
    setTimeFormat("UTC", "24h");
    expect(formatDateTime("2026-12-29T00:00:00Z")).toBe("29/12/26, 00:00:00");
  });
  it("a zone the browser does not know leaves its own", () => {
    setTimeFormat("auto", "24h");
    const own = timeZone();
    setTimeFormat("Mars/Olympus", "24h");
    expect(timeZone()).toBe(own);
  });
});
