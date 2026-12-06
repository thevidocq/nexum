import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";

export interface MenuItem {
  label: string;
  onSelect: () => void;
  disabled?: boolean;
}

/** A button that opens a list of secondary actions. Closes on selection, outside click and Escape. */
export function Menu({ label, items }: { label: string; items: MenuItem[] }) {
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

  if (!items.length) return null;
  return (
    <div className="menu" ref={ref}>
      <button className="btn" type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {label} <Icon name="chevron" size={14} />
      </button>
      {open && (
        <div className="menu-list" role="menu">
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
