import type { ReactNode } from "react";
import { Icon } from "./Icon";

/* The order of the alarm queue and of the case list: a click on a column's heading sorts by it, another one reverses it.
   In the address as `sort=title` or `sort=-title`; none: the most severe first. */

export const DEFAULT_SORT = "-severity";
/** The columns that make more sense from the highest value at the first click. */
const HIGHEST_FIRST = new Set(["severity", "composition"]);

export function nextSort(current: string, column: string): string {
  if (current === column) return `-${column}`;
  if (current === `-${column}`) return column;
  return HIGHEST_FIRST.has(column) ? `-${column}` : column;
}

export function SortHeader({ column, sort, onSort, className, children }: {
  column: string; sort: string; onSort: (sort: string) => void; className?: string; children: ReactNode;
}) {
  const active = sort === column || sort === `-${column}`;
  const descending = active ? sort.startsWith("-") : HIGHEST_FIRST.has(column);
  return (
    <th className={className} aria-sort={!active ? undefined : descending ? "descending" : "ascending"}>
      <button type="button" className={`sort-head${active ? " active" : ""}${descending ? " desc" : ""}`} onClick={() => onSort(nextSort(sort, column))}>
        {children}<Icon name="arrow-up" size={12} />
      </button>
    </th>
  );
}
