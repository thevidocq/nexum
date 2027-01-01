import type { Investigation, InvestigationStep, Verdict } from "../../../api/types";

/** A row of the screening: an action of the agent (query, lookup, Mentis consultation, correlation) with the
 *  reasoning that led to it (the plan text the model wrote just before, if any; for Mentis, the question). */
export interface ScreeningRow {
  step: InvestigationStep; reason: string | null;
  /** The plans that led to it, by step number: what is cited of them shows here. */
  plans?: number[];
}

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
  let plans: number[] = [];
  for (const step of run.steps) {
    if (step.kind === "request" || step.kind === "triage" || step.kind === "verdict") continue;
    // What the case's other alarms turned out to be: read before the classification, which tells it.
    if (step.kind === "analysis") continue;
    if (step.kind === "context" && stageOf(step) === "classification") continue;
    if (step.kind === "plan" && step.data.guidance) {  // the guidance of another threat, asked for on the way
      rows.push({ step, reason: [...reason, step.data.text].filter(Boolean).join("\n\n") || null, plans });
      reason = [];
      plans = [];
      continue;
    }
    if (step.kind === "plan") {
      plans.push(step.seq);
      if (step.data.text) reason.push(step.data.text);
      continue;
    }
    // A consultation of Mentis has its own reason: the question asked (the model's text before it is not shown).
    rows.push({ step, reason: step.kind === "context" ? null : reason.length ? reason.join("\n\n") : null, plans });
    reason = [];
    plans = [];
  }
  return rows;
}

/** The row that shows a step: the step's own, or for a plan the action it led to. None for what is shown elsewhere (the
 *  classification, what the case's other alarms turned out to be). */
export function rowSeq(rows: ScreeningRow[], seq: number): number | undefined {
  return rows.find((r) => r.step.seq === seq || r.plans?.includes(seq))?.step.seq;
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

/** The answer the verdict gave to an analyst's request (a follow-up question), found by its text, with its number
 *  among the verdict's questions. */
export function requestAnswer(run: Investigation, text: string): { n: number; status: string; answer?: string | null } | null {
  const qs = run.result?.verdict?.questions ?? [];
  const i = qs.findIndex((q) => q.source === "analyst" && q.question.trim() === text.trim().slice(0, 1000).trim());
  return i < 0 ? null : { n: i + 1, status: qs[i].status, answer: qs[i].answer };
}

/** The verdict's evidence by screening row: what each finding rests on, shown in the detail of its step. */
export function evidenceByRow(run: Investigation, rows: ScreeningRow[]): Map<number, { n: number; finding: string }[]> {
  const out = new Map<number, { n: number; finding: string }[]>();
  for (const e of run.result?.verdict?.evidence ?? []) {
    for (const seq of new Set(e.steps.map((s) => rowSeq(rows, s)))) {
      if (seq !== undefined) out.set(seq, [...(out.get(seq) ?? []), { n: e.n, finding: e.finding }]);
    }
  }
  return out;
}

/** The classification's consultation of Mentis, kept on the triage step or, for older runs, as its own step. */
export function classificationContext(run: Investigation, triage: InvestigationStep) {
  return triage.data.context ?? run.steps.find((s) => s.kind === "context" && stageOf(s) === "classification")?.data ?? null;
}

export function isBusy(run?: Investigation): boolean {
  return !!run && (run.status === "queued" || run.status === "running");
}

/** A follow-up that did not get to a verdict: it takes nothing away from the verdict it was to continue. */
export function isFailedFollowUp(run: Investigation): boolean {
  return !!run.question && run.status === "failed";
}

/** The run whose result stands (runs newest first): the latest, or the verdict before the follow-ups that failed. */
export function standingRun(runs: Investigation[]): Investigation | undefined {
  const latest = runs[0];
  if (!latest || !isFailedFollowUp(latest)) return latest;
  const before = runs.find((r) => r.investigation_id === latest.investigation_id && !isFailedFollowUp(r));
  return before?.result?.verdict ? before : latest;
}

/** The alarm's investigations, newest first, each as its first run (a follow-up continues an investigation; starting
 *  again begins a new one). */
function investigationsOf(runs: Investigation[]): Investigation[] {
  return runs.filter((r) => r.id === r.investigation_id);
}

/** The investigations to choose from, newest first. An alarm's own analysis made for its case's verdict is in the list
 *  of *Show analysis*, not another investigation. */
export function ownInvestigations(runs: Investigation[]): Investigation[] {
  const parts = new Set(runs.flatMap((r) => (r.analyses ?? []).filter((a) => !a.kept).map((a) => a.run_id)));
  return investigationsOf(runs).filter((r) => !parts.has(r.id));
}

/** The number of an investigation, the first one is 1; none for one that is not among those to choose from. */
export function investigationNumber(runs: Investigation[], investigationId: string): number | null {
  const own = ownInvestigations(runs);
  const at = own.findIndex((r) => r.id === investigationId);
  return at < 0 ? null : own.length - at;
}

/** The runs of one investigation, oldest first: its first run, then the follow-ups. */
export function runsOf(runs: Investigation[], investigationId: string): Investigation[] {
  return runs.filter((r) => r.investigation_id === investigationId).reverse();
}

/** The analyst's request of a follow-up: its step, or (a run that waits, or failed before its first step) the run's
 *  own text, without a step number. */
export type Request = Pick<InvestigationStep, "data" | "created_at"> & { seq: number | null };

/** A run's share of the investigation's screening: the analyst's request it answers (a follow-up), the verdict at
 *  that point, and its rows. `offset` renumbers runs from before step numbers ran across an investigation. */
export interface ScreeningPart {
  run: Investigation; rows: ScreeningRow[]; request: Request | null; before: Verdict | null; offset: number;
}

export function screeningParts(group: Investigation[]): ScreeningPart[] {
  let last = 0;
  let verdict: Verdict | null = null;
  return group.map((run) => {
    const request: Request | null = run.steps.find((s) => s.kind === "request")
      ?? (run.question ? { seq: null, created_at: run.created_at, data: { text: run.question, by: run.requested_label } } : null);
    const first = Math.min(...run.steps.map((s) => s.seq));
    const offset = run.steps.length && first <= last ? last - first + 1 : 0;
    last = Math.max(last, ...run.steps.map((s) => s.seq + offset));
    const part = { run, rows: screeningRows(run), request, before: request ? verdict : null, offset };
    verdict = run.result?.verdict ?? verdict;
    return part;
  });
}

/** How long a run worked, from its start to its end (the time in the queue is not counted). That of a case began with the
 *  first of the analyses of its alarms made for it, before its own part; those it found already made are not counted.
 *  Null while it has not ended, or when it never began. */
export function runTime(run: Pick<Investigation, "created_at" | "started_at" | "finished_at" | "analyses">): number | null {
  if (!run.started_at || !run.finished_at) return null;
  const asked = Date.parse(run.created_at);
  const began = (run.analyses ?? []).flatMap((a) => (!a.kept && a.started_at && Date.parse(a.started_at) >= asked ? [Date.parse(a.started_at)] : []));
  return Date.parse(run.finished_at) - Math.min(Date.parse(run.started_at), ...began);
}

/** How long each run that ended worked, by its id: those given and the analyses of the alarms of a case. */
export function runTimes(runs: Pick<Investigation, "id" | "created_at" | "started_at" | "finished_at" | "analyses">[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const r of runs) {
    for (const a of r.analyses ?? []) if (a.run_id && a.started_at && a.finished_at) out.set(a.run_id, Date.parse(a.finished_at) - Date.parse(a.started_at));
  }
  for (const r of runs) { const ms = runTime(r); if (ms !== null) out.set(r.id, ms); }
  return out;
}
