import type { ChangeEvent } from "react";

/** Whole-number settings fields: an empty or partial entry (while typing) changes nothing, decimals are cut off,
 *  so a cleared field never sends 0 and a decimal never reaches the server's integer check. */
export function onInt(e: ChangeEvent<HTMLInputElement>, apply: (n: number) => void): void {
  const n = Number.parseInt(e.target.value, 10);
  if (!Number.isNaN(n)) apply(n);
}
