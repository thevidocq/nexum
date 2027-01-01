import { timeZone } from "../i18n";
import { dayStart, fromLocal } from "./zoned";

/** A time range for a list, kept in the URL as one string:
 *  ""            all time
 *  "rel:15m"     the last n minutes / hours / days (m, h, d)
 *  "today", "yesterday", "week" (this week, from Monday)
 *  "abs:<from>|<to>"  absolute, ISO times; either side may be empty (open). */
export type Unit = "m" | "h" | "d";
export const PRESETS = ["rel:15m", "rel:1h", "rel:4h", "rel:24h", "rel:7d", "rel:30d", "today", "yesterday", "week", ""] as const;

export function parseRel(v: string): { n: number; unit: Unit } | null {
  const m = /^rel:(\d{1,4})([mhd])$/.exec(v);
  return m ? { n: Number(m[1]), unit: m[2] as Unit } : null;
}

export function parseAbs(v: string): { from: string; to: string } | null {
  if (!v.startsWith("abs:")) return null;
  const [from = "", to = ""] = v.slice(4).split("|");
  // A date field takes a year of five or six digits, which is no date: ignored, or the page could not be shown.
  if ([from, to].some((x) => x && Number.isNaN(Date.parse(x)))) return null;
  return { from, to };
}

const MS: Record<Unit, number> = { m: 60_000, h: 3_600_000, d: 86_400_000 };

/** The bounds sent to the API (ISO, UTC), computed at the time of the request. Days and typed times are of the user's time zone. */
export function bounds(v: string, now = new Date(), zone = timeZone()): { from?: string; to?: string } {
  const rel = parseRel(v);
  if (rel) return { from: new Date(now.getTime() - rel.n * MS[rel.unit]).toISOString() };
  if (v === "today") return { from: dayStart(now, zone).toISOString() };
  if (v === "yesterday") return { from: dayStart(now, zone, 1).toISOString(), to: dayStart(now, zone).toISOString() };
  if (v === "week") return { from: dayStart(now, zone, "week").toISOString() };
  const abs = parseAbs(v);
  if (abs) return { from: abs.from ? fromLocal(abs.from, zone).toISOString() : undefined, to: abs.to ? fromLocal(abs.to, zone).toISOString() : undefined };
  return {};
}
