import type { Investigation, InvestigationStep } from "../../../api/types";

/** A row of the screening: an action of the agent (query, lookup, Mentis consultation, correlation) with the
 *  reasoning that led to it (the plan text the model wrote just before, if any; for Mentis, the question). */
export interface ScreeningRow { step: InvestigationStep; reason: string | null }

/** The stage of the investigation a step belongs to (recorded on the step by the agent). */
function stageOf(step: InvestigationStep): string {
  if (step.data.stage) return step.data.stage as string;
  return step.kind === "triage" ? "classification" : step.kind === "verdict" ? "verdict" : "screening";
}

/** The screening of a run as rows: the classification, the verdict and the analyst's request are shown elsewhere;
 *  the model's plan text is not an action, it becomes the reason of the action that follows it. */
export function screeningRows(run: Investigation): ScreeningRow[] {
  const rows: ScreeningRow[] = [];
  let reason: string[] = [];
  for (const step of run.steps) {
    if (step.kind === "request" || step.kind === "triage" || step.kind === "verdict") continue;
    if (step.kind === "context" && stageOf(step) === "classification") continue;
    if (step.kind === "plan") {
      if (step.data.text) reason.push(step.data.text);
      continue;
    }
    // A consultation of Mentis has its own reason: the question asked (the model's text before it is not shown).
    rows.push({ step, reason: step.kind === "context" ? null : reason.length ? reason.join("\n\n") : null });
    reason = [];
  }
  return rows;
}

/** The row that shows a step: the step's own, or for a step that is not a row (a plan) the action it led to. */
export function rowSeq(rows: ScreeningRow[], seq: number): number | undefined {
  return (rows.find((r) => r.step.seq === seq) ?? rows.find((r) => r.step.seq > seq))?.step.seq;
}

/** The verdict's questions each row answers, as their ids (Q1, Q2, …), by row step number. */
export function questionsByRow(run: Investigation, rows: ScreeningRow[]): Map<number, string[]> {
  const out = new Map<number, string[]>();
  (run.result?.verdict?.questions ?? []).forEach((q, i) => {
    for (const seq of new Set(q.steps.map((s) => rowSeq(rows, s)))) {
      if (seq !== undefined) out.set(seq, [...(out.get(seq) ?? []), `Q${i + 1}`]);
    }
  });
  return out;
}

/** The latest run that classified the alarm (a follow-up starts at the screening and has no classification). */
export function latestClassification(runs: Investigation[]): { run: Investigation; step: InvestigationStep } | null {
  for (const run of runs) { // newest first
    const step = run.steps.find((s) => s.kind === "triage");
    if (step) return { run, step };
  }
  return null;
}

/** The classification's consultation of Mentis, kept on the triage step or, for older runs, as its own step. */
export function classificationContext(run: Investigation, triage: InvestigationStep) {
  return triage.data.context ?? run.steps.find((s) => s.kind === "context" && stageOf(s) === "classification")?.data ?? null;
}

export function isBusy(run?: Investigation): boolean {
  return !!run && (run.status === "queued" || run.status === "running");
}
