import type { Investigation, InvestigationStep } from "../../api/types";

export interface TraceItem { run: Investigation; step: InvestigationStep }

/** What Mentis said is shown inside the step it belongs to, not as a step of its own: the classification's
 *  consultation inside the classification, a question asked during the screening inside the step it follows (the
 *  query or lookup that raised it), the enrichment of what emerged inside the verdict. A consultation with no such
 *  step yet (the verdict still to come) stays on its own. */
export function groupTrace(runs: Investigation[]): { items: TraceItem[]; mentis: Map<string, InvestigationStep[]> } {
  const items: TraceItem[] = [];
  const mentis = new Map<string, InvestigationStep[]>();
  const attach = (host: TraceItem, step: InvestigationStep) => {
    const key = `${host.run.id}:${host.step.seq}`;
    mentis.set(key, [...(mentis.get(key) ?? []), step]);
  };
  for (const run of runs) {
    const steps = run.steps;
    steps.forEach((step, i) => {
      if (step.kind !== "context") {
        items.push({ run, step });
        return;
      }
      const enrichment = step.data.enrichment === true || /emerged from the logs/.test(step.data.question ?? "");
      const classification = step.data.stage === "classification";
      const host = enrichment ? steps.slice(i + 1).find((s) => s.kind === "verdict")
        : classification ? steps.slice(i + 1).find((s) => s.kind === "triage")
          : [...steps.slice(0, i)].reverse().find((s) => s.kind !== "context");
      if (host) {
        attach({ run, step: host }, step);  // an enrichment's verdict comes later: keyed now, rendered with it
      } else {
        items.push({ run, step });
      }
    });
  }
  return { items, mentis };
}
