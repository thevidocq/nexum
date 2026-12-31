import type { Investigation, Verdict } from "../../api/types";

/** What a new analysis of the case says that the one before did not: a comparison of the two verdicts, nothing else. */
export interface Changes {
  added: Changed[];
  removed: Changed[];
  /** The alarm the verdict is about, before and now, when it is another one. */
  main: [string, string] | null;
  outcome: [Verdict["outcome"], Verdict["outcome"]] | null;
  severity: [string, string] | null;
}
export interface Changed { id: string; name: string; reason: string | null; unproven: boolean }

/** The verdict of the case before `run` (runs newest first). */
export function previousOf(runs: Investigation[], run: Investigation): Investigation | undefined {
  return runs.slice(runs.indexOf(run) + 1).find((r) => r.case_id === run.case_id && r.status === "succeeded" && r.result?.verdict);
}

export function changesOf(before: Investigation, now: Investigation, nameOf: (id: string) => string | undefined,
  /** The alarms in the case now: those linked in another case are the others. */
  inCase: (id: string) => boolean): Changes {
  const a = before.result!.verdict!, b = now.result!.verdict!;
  const links = (r: Investigation, v: Verdict) => new Map([[r.alarm_id, undefined], ...(v.chain?.alarms ?? []).map((x) => [x.alarm_id, x] as const)] as
    [string, NonNullable<Verdict["chain"]>["alarms"][number] | undefined][]);
  const was = links(before, a), is = links(now, b);
  const unproven = new Map((b.chain?.unproven ?? []).map((x) => [x.alarm_id, x]));
  const out = new Map((b.chain?.left_out ?? []).map((x) => [x.alarm_id, x.reason]));
  // Of those in the case, only the ones the new verdict was given: one confirmed or closed since is not among its links, and was
  // not taken out. One of another case is linked anew by each verdict: no longer linked, it is a difference.
  const given = new Set([...(b.chain?.assessed ?? []), ...unproven.keys(), ...out.keys()]);
  const name = (id: string, x?: { ref: string | null; title: string }) => x?.ref ?? x?.title ?? nameOf(id) ?? "—";
  return {
    added: [...is].filter(([id, x]) => x && !was.has(id)).map(([id, x]) => ({ id, name: name(id, x), reason: x!.reason ?? null, unproven: false })),
    removed: [...was].filter(([id]) => !is.has(id) && (given.has(id) || !inCase(id))).map(([id, x]) => ({ id, name: name(id, x),
      reason: unproven.get(id)?.why ?? out.get(id) ?? null, unproven: unproven.has(id) })),
    main: before.alarm_id !== now.alarm_id ? [name(before.alarm_id), name(now.alarm_id)] : null,
    outcome: a.outcome !== b.outcome ? [a.outcome, b.outcome] : null,
    severity: a.severity && b.severity && a.severity.to !== b.severity.to ? [a.severity.to, b.severity.to] : null,
  };
}
