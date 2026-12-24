type Sections = Record<string, object | undefined>;

const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

/** The unsaved changes of a settings page over what the server has now: read again while someone writes (another tab, the
 *  Guardrails page, someone else), the page takes the new values and keeps the fields being changed.
 *  `before`: what the draft started from; `now`: the new values. A section missing is inherited. */
export function rebase<T extends object>(draft: T, before: T, now: T): T {
  const [mine, from, to] = [draft as Sections, before as Sections, now as Sections];
  const out: Sections = { ...to };
  for (const s of new Set([...Object.keys(mine), ...Object.keys(from)])) {
    if (same(mine[s], from[s])) continue;
    if (!mine[s]) { delete out[s]; continue; }
    const [m, f] = [mine[s] as Record<string, unknown>, (from[s] ?? {}) as Record<string, unknown>];
    out[s] = { ...m, ...to[s], ...Object.fromEntries(Object.entries(m).filter(([k, v]) => !same(v, f[k]))) };
  }
  return out as T;
}
