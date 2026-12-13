/** What a run's result says of the model's context window: the steps whose results the model saw shortened, and
 * whether the model's server likely cut the conversation itself. */
export interface ContextUse {
  shortened: number[];
  cut: boolean;
  window: number;
}

export function contextOf(result: unknown): ContextUse | null {
  const c = (result as { context?: Partial<ContextUse> | null } | null)?.context;
  if (!c || !c.window) return null;
  const shortened = [...(c.shortened ?? [])].sort((a, b) => a - b);
  if (!shortened.length && !c.cut) return null;
  return { shortened, cut: !!c.cut, window: c.window };
}

/** Step numbers as ranges: 3, 4, 5, 8 → "3–5, 8". */
export function stepRanges(steps: number[]): string {
  const out: string[] = [];
  let i = 0;
  while (i < steps.length) {
    let j = i;
    while (j + 1 < steps.length && steps[j + 1] === steps[j] + 1) j++;
    out.push(i === j ? String(steps[i]) : `${steps[i]}–${steps[j]}`);
    i = j + 1;
  }
  return out.join(", ");
}
