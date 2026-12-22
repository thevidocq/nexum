import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "./Icon";

/** A toolbar control: "Label  value ▾" that opens a list. Closes on outside click and Escape. */
export function Popover({ label, value, active, children, align = "left", strong }: {
  label: string; value: ReactNode; active?: boolean; children: (close: () => void) => ReactNode; align?: "left" | "right"; strong?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);
  return (
    <div className="filter" ref={ref}>
      <button type="button" className={`filter-btn${active ? " active" : ""}${strong ? " view" : ""}`} aria-haspopup="menu" aria-expanded={open}
        onClick={() => setOpen((o) => !o)}>
        <span>{label}</span><span className="filter-value">{value}</span><Icon name="chevron" size={13} />
      </button>
      {open && <div className={`filter-list ${align}`} role="menu" aria-label={label}>{children(() => setOpen(false))}</div>}
    </div>
  );
}

export interface Option<T extends string> {
  value: T;
  label: ReactNode;
  /** Shorter text for the button ("All" instead of "All organizations"); the list shows `label`. */
  short?: string;
  count?: number;
  /** A heading shown above the first option of each group (options of a group are consecutive). */
  group?: string;
}

/** One value out of a list (view, organization, source, order). */
export function SelectFilter<T extends string>({ label, value, options, onChange, active, align, strong }: {
  label: string; value: T; options: Option<T>[]; onChange: (v: T) => void; active?: boolean; align?: "left" | "right"; strong?: boolean;
}) {
  const current = options.find((o) => o.value === value);
  return (
    <Popover label={label} active={active} align={align} strong={strong} value={<>{current?.short ?? current?.label}{current?.count !== undefined && <span className="filter-count">{current.count}</span>}</>}>
      {(close) => options.map((o, i) => (
        <Fragment key={o.value}>
          {o.group !== options[i - 1]?.group && (
            <>{i > 0 && <div className="filter-sep" role="separator" />}{o.group && <div className="filter-group">{o.group}</div>}</>
          )}
          <button type="button" role="menuitemradio" aria-checked={o.value === value}
            className={o.value === value ? "selected" : ""} onClick={() => { onChange(o.value); close(); }}>
            <span>{o.label}</span>{o.count !== undefined && <span className="filter-count">{o.count}</span>}
          </button>
        </Fragment>
      ))}
    </Popover>
  );
}

/** Any number of values (severity); none selected means all. */
export function MultiFilter<T extends string>({ label, values, options, onChange, allLabel, onlyLabel }: {
  label: string; values: T[]; options: Option<T>[]; onChange: (v: T[]) => void; allLabel: string; onlyLabel: string;
}) {
  const shown = values.length ? options.filter((o) => values.includes(o.value)) : [];
  return (
    <Popover label={label} active={values.length > 0}
      value={shown.length ? shown.map((o) => o.short ?? o.value).join(", ") : allLabel}>
      {(close) => (
        <>
          {options.map((o) => (
            <div key={o.value} className="filter-check">
              <label>
                <input type="checkbox" role="menuitemcheckbox" aria-checked={values.includes(o.value)} checked={values.includes(o.value)}
                  onChange={() => onChange(values.includes(o.value) ? values.filter((v) => v !== o.value) : [...values, o.value])} />
                <span>{o.label}</span>
                {o.count !== undefined && <span className="filter-count">{o.count}</span>}
              </label>
              <button type="button" className="filter-only" onClick={() => { onChange([o.value]); close(); }}>{onlyLabel}</button>
            </div>
          ))}
          <div className="filter-foot"><button type="button" onClick={() => { onChange([]); close(); }}>{allLabel}</button></div>
        </>
      )}
    </Popover>
  );
}
