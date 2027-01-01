import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./en.json";
import it from "./it.json";

export const LANGUAGES = ["en", "it"] as const;
const STORAGE_KEY = "nexum.language";

function initialLanguage(): string {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && (LANGUAGES as readonly string[]).includes(saved)) return saved;
  } catch {
    /* storage unavailable */
  }
  return navigator.language?.toLowerCase().startsWith("it") ? "it" : "en";
}

type Texts = { [key: string]: string | Texts };
/** Italian has a plural form of its own for whole millions ("many"), worded as the others: without it the English text shows. */
function withMillions(texts: Texts): Texts {
  const out: Texts = {};
  for (const [k, v] of Object.entries(texts)) {
    out[k] = typeof v === "object" ? withMillions(v) : v;
    if (k.endsWith("_other")) out[k.replace(/_other$/, "_many")] = v;
  }
  return out;
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, it: { translation: withMillions(it) } },
  lng: initialLanguage(),
  fallbackLng: "en",
  interpolation: { escapeValue: false },
  returnNull: false,
});

export function setLanguage(lang: string): void {
  void i18n.changeLanguage(lang);
  document.documentElement.lang = lang;
  try {
    localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    /* storage unavailable */
  }
}

document.documentElement.lang = i18n.language;

/** How numbers and dates are written: English with the day first and the 24-hour clock, as a SOC reads times. */
export function locale(): string {
  return i18n.language === "it" ? "it-IT" : "en-GB";
}

/** Numbers in the user's language (24.576 in Italian, 24,576 in English). */
export function formatNumber(n: number, decimals?: number): string {
  return n.toLocaleString(locale(),
    decimals == null ? undefined : { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

/** How the user reads times: the time zone ("auto": the browser's) and the clock. Set from the user's profile. */
export type HourFormat = "24h" | "12h";
let zone: string | undefined;
let clock: HourFormat = "24h";
export function setTimeFormat(timeZone: string | null | undefined, hours: HourFormat | null | undefined): void {
  zone = timeZone && timeZone !== "auto" && known(timeZone) ? timeZone : undefined;
  clock = hours ?? "24h";
  document.documentElement.dataset.hours = clock;
}

/** A zone chosen on another browser may be unknown to this one: its own applies then. */
function known(timeZone: string): boolean {
  try { return !!new Intl.DateTimeFormat("en", { timeZone }); } catch { return false; }
}

/** The time zone in which times are shown. */
export function timeZone(): string {
  return zone ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
}

/** Date and time in full, to the second, in the user's language, time zone and clock: the one way a moment is written. */
export function formatDateTime(iso: Date | string | null | undefined): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat(locale(), { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
    timeZone: zone, hourCycle: clock === "12h" ? "h12" : "h23" })
    .formatToParts(new Date(iso)).map((p) => (p.type === "dayPeriod" ? p.value.toUpperCase() : p.value)).join("");
}

export default i18n;

/** "3 min ago", "2 h ago" in the user's language. */
export function formatRelative(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "—";
  const secs = Math.round((new Date(iso).getTime() - now) / 1000);
  const rtf = new Intl.RelativeTimeFormat(i18n.language, { numeric: "auto", style: "short" });
  const abs = Math.abs(secs);
  if (abs < 60) return rtf.format(secs, "second");
  if (abs < 3600) return rtf.format(Math.round(secs / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(secs / 3600), "hour");
  return rtf.format(Math.round(secs / 86400), "day");
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${ms} ms`;
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ${s % 60} s`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

/** In short, for a list: to the minute ("11 min", "1 h 5 min"), under a minute in seconds. */
export function formatMinutes(ms: number): string {
  const m = Math.round(ms / 60_000);
  if (ms < 60_000) return `${Math.round(ms / 1000)} s`;
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}
