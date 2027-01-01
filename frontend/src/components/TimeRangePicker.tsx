import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { formatDateTime, timeZone } from "../i18n";
import { Icon } from "./Icon";
import { PRESETS, parseAbs, parseRel, type Unit } from "./timeRange";
import { fromLocal } from "./zoned";

type Tab = "presets" | "relative" | "dates" | "datetime";
const TABS: Tab[] = ["presets", "relative", "dates", "datetime"];

/** A toolbar control for the time range of a list, as in a SIEM: presets, the last n units, a range of days, or a
 *  range of dates and times. The value is a string (see timeRange.ts); "" is all time. */
export function TimeRangePicker({ value, onChange, align = "right" }: {
  value: string; onChange: (v: string) => void; align?: "left" | "right";
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<Tab>("presets");
  const ref = useRef<HTMLDivElement>(null);
  const rel0 = parseRel(value);
  const abs0 = parseAbs(value);
  const [n, setN] = useState(String(rel0?.n ?? 24));
  const [unit, setUnit] = useState<Unit>(rel0?.unit ?? "h");
  const [from, setFrom] = useState(abs0?.from ?? "");
  const [to, setTo] = useState(abs0?.to ?? "");

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);

  // A date typed in the days tab becomes a time of that day in the other one: whole, or its field would show empty.
  const show = (next: Tab) => {
    if (next === "datetime") {
      setFrom((f) => (f.length === 10 ? `${f}T00:00` : f));
      setTo((u) => (u.length === 10 ? `${u}T23:59` : u));
    }
    setTab(next);
  };
  const apply = (v: string) => { onChange(v); setOpen(false); };
  const label = rangeLabel(value, t);
  const nOk = /^\d{1,4}$/.test(n) && Number(n) > 0;
  const datesOnly = tab === "dates";
  const absOk = (from || to) && (!from || !to || from <= to);

  return (
    <div className="filter" ref={ref}>
      <button type="button" className={`filter-btn${value ? " active" : ""}`} aria-haspopup="dialog" aria-expanded={open}
        onClick={() => setOpen((o) => !o)}>
        <Icon name="clock" size={14} /><span className="filter-value">{label}</span><Icon name="chevron" size={13} />
      </button>
      {open && (
        <div className={`time-pop ${align}`} role="dialog" aria-label={t("time.title")}>
          <div className="time-tabs" role="tablist" aria-orientation="vertical">
            {TABS.map((k) => (
              <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => show(k)}>{t(`time.tab_${k}`)}</button>
            ))}
          </div>
          <div className="time-body">
            {tab === "presets" && (
              <div className="time-presets">
                {PRESETS.map((p) => (
                  <button key={p} type="button" className={p === value ? "selected" : ""} onClick={() => apply(p)}>{rangeLabel(p, t)}</button>
                ))}
              </div>
            )}
            {tab === "relative" && (
              <form className="time-form" onSubmit={(e) => { e.preventDefault(); if (nOk) apply(`rel:${Number(n)}${unit}`); }}>
                <div className="time-sub">{t("time.last")}</div>
                <div className="time-row">
                  <input className="input num" inputMode="numeric" value={n} aria-label={t("time.amount")}
                    onChange={(e) => setN(e.target.value.replace(/\D/g, "").slice(0, 4))} />
                  <select className="input" value={unit} aria-label={t("time.unit")} onChange={(e) => setUnit(e.target.value as Unit)}>
                    <option value="m">{t("time.unit_m")}</option><option value="h">{t("time.unit_h")}</option><option value="d">{t("time.unit_d")}</option>
                  </select>
                </div>
                <div className="time-foot"><span className="muted">{t("time.until_now")}</span>
                  <button className="btn primary" type="submit" disabled={!nOk}>{t("time.apply")}</button></div>
              </form>
            )}
            {(tab === "dates" || tab === "datetime") && (
              <form className="time-form" onSubmit={(e) => {
                e.preventDefault();
                if (!absOk) return;
                // A day range: from the start of the first day to the end of the last.
                const f = datesOnly && from ? `${from.slice(0, 10)}T00:00` : from;
                const u = datesOnly && to ? `${to.slice(0, 10)}T23:59:59` : to;
                apply(`abs:${f}|${u}`);
              }}>
                <label className="field"><span>{t("time.from")}</span>
                  <input className="input" type={datesOnly ? "date" : "datetime-local"} value={datesOnly ? from.slice(0, 10) : from}
                    onChange={(e) => setFrom(e.target.value)} /></label>
                <label className="field"><span>{t("time.to")}</span>
                  <input className="input" type={datesOnly ? "date" : "datetime-local"} value={datesOnly ? to.slice(0, 10) : to}
                    onChange={(e) => setTo(e.target.value)} />
                  {from && to && from > to && <span className="hint error">{t("time.order")}</span>}</label>
                <div className="time-foot"><span className="muted">{t("time.local", { zone: timeZone() })}</span>
                  <button className="btn primary" type="submit" disabled={!absOk}>{t("time.apply")}</button></div>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/** "Last 24 hours", "Today", "12/21 08:00 – 12/21 18:00", "All time". */
export function rangeLabel(v: string, t: (k: string, o?: Record<string, unknown>) => string): string {
  if (!v) return t("time.all");
  const rel = parseRel(v);
  if (rel) return t(`time.last_${rel.unit}`, { count: rel.n });
  if (v === "today" || v === "yesterday" || v === "week") return t(`time.${v}`);
  const abs = parseAbs(v);
  if (abs) {
    const f = abs.from ? formatDateTime(fromLocal(abs.from, timeZone())) : "…";
    const u = abs.to ? formatDateTime(fromLocal(abs.to, timeZone())) : "…";
    return `${f} – ${u}`;
  }
  return t("time.all");
}
