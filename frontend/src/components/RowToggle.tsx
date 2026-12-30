import type { ReactNode } from "react";

/** The control of a table row that opens its detail: the row takes the click of the mouse, this button the keyboard and the
 *  screen reader. Its click goes up to the row. */
export function RowToggle({ open, className = "", children }: { open: boolean; className?: string; children: ReactNode }) {
  return <button type="button" className={`row-toggle ${className}`} aria-expanded={open}>{children}</button>;
}
