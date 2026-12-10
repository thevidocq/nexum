import type { Investigation, InvestigationStep } from "../../../api/types";

export type Phase = "request" | "classification" | "screening" | "enrichment" | "verdict";

/** The stage of the investigation a step belongs to (recorded on the step by the agent). */
export function phaseOf(step: InvestigationStep): Phase {
  if (step.kind === "request") return "request";
  if (step.data.stage) return step.data.stage as Phase;
  return step.kind === "triage" ? "classification" : step.kind === "verdict" ? "verdict" : "screening";
}

/** A Mentis consultation about what emerged from the queries, before the verdict (shown with the verdict). */
export function isEnrichment(step: InvestigationStep): boolean {
  return step.kind === "context" && (step.data.enrichment === true || /emerged from the logs/.test(step.data.question ?? ""));
}

/** One run's steps by section: the analyst's request, the classification (with any Mentis consultation of it), the
 *  screening steps in order, the verdict (with the enrichment of what emerged). */
export function sections(run: Investigation) {
  const request = run.steps.filter((s) => s.kind === "request");
  const triage = run.steps.find((s) => s.kind === "triage");
  const classificationContext = run.steps.filter((s) => s.kind === "context" && phaseOf(s) === "classification");
  const verdict = run.steps.find((s) => s.kind === "verdict");
  const enrichment = run.steps.filter(isEnrichment);
  const screening = run.steps.filter((s) => !["request", "triage", "verdict"].includes(s.kind)
    && !(s.kind === "context" && (phaseOf(s) === "classification" || isEnrichment(s))));
  return { request, triage, classificationContext, screening, verdict, enrichment };
}
