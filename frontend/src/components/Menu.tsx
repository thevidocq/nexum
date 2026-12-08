import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Icon } from "./Icon";

export interface MenuItem {
  label: string;
  onSelect: () => void;
  disabled?: boolean;
}

/** A button that opens a list of secondary actions. Closes on selection, outside click and Escape. The list opens
 *  under the button, aligned to its right edge; when that would run past the left edge of the page area (the button
 *  sits at the start of a line), it aligns to the button's left edge instead. */
export function Menu({ label, items }: { label: string; items: MenuItem[] }) {
  const [open, setOpen] = useState(false);
  const [alignLeft, setAlignLeft] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!open || !list.current || !ref.current) { setAlignLeft(false); return; }
    const area = ref.current.closest(".main") ?? document.documentElement;
    const left = area === document.documentElement ? 0 : area.getBoundingClientRect().left;
    const box = list.current.getBoundingClientRect();
    if (!alignLeft && box.left < left + 8) setAlignLeft(true);
  }, [open, alignLeft]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);

  if (!items.length) return null;
  return (
    <div className="menu" ref={ref}>
      <button className="btn" type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {label} <Icon name="chevron" size={14} />
      </button>
      {open && (
        <div ref={list} className={alignLeft ? "menu-list left" : "menu-list"} role="menu">
          {items.map((i) => (
            <button key={i.label} type="button" role="menuitem" disabled={i.disabled}
              onClick={() => { setOpen(false); i.onSelect(); }}>
              {i.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
