/** Calendar times in a time zone other than the browser's: what a clock there shows, and the moment it is. */

/** What the clock of the zone shows at a moment, as if it were UTC (ms). */
function clockAt(ms: number, timeZone: string): number {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone, hourCycle: "h23", year: "numeric", month: "numeric",
    day: "numeric", hour: "numeric", minute: "numeric", second: "numeric" }).formatToParts(ms).map((x) => [x.type, Number(x.value)]));
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
}

/** The moment at which the clock of the zone shows that time (ms as if UTC). */
function momentOf(clock: number, timeZone: string): Date {
  let ms = clock;
  for (let i = 0; i < 2; i++) ms += clock - clockAt(ms, timeZone); // twice: the first guess may be across a change of the clock
  return new Date(ms);
}

/** A time as a form gives it ("2026-12-21T08:00") is of the zone; one that says its own (Z, +01:00) is left as it is. */
export function fromLocal(text: string, timeZone: string): Date {
  if (/(Z|[+-]\d\d:?\d\d)$/.test(text)) return new Date(text);
  return momentOf(Date.parse(text.length === 10 ? text : `${text}Z`), timeZone);
}

/** Midnight in the zone, `back` days before the day of `now` there; `week`: that of its Monday. */
export function dayStart(now: Date, timeZone: string, back: number | "week" = 0): Date {
  const day = new Date(Math.floor(clockAt(Math.floor(now.getTime() / 1000) * 1000, timeZone) / 86_400_000) * 86_400_000);
  day.setUTCDate(day.getUTCDate() - (back === "week" ? (day.getUTCDay() + 6) % 7 : back));
  return momentOf(day.getTime(), timeZone);
}
