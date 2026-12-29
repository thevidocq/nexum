import { useTranslation } from "react-i18next";
import type { CaseAnalysis, Investigation } from "../../../api/types";
import { analysisOutcome } from "./StepTable";

/** The investigations among them: those to count and to open. */
export function investigated(analyses: CaseAnalysis[]): (CaseAnalysis & { run_id: string })[] {
  return analyses.filter((a): a is CaseAnalysis & { run_id: string } => a.run_id !== null);
}

/** The analyses of a case on the analysis page, the verdict of the case last: the one chosen is shown under it. */
export function CaseAnalysisPicker({ analyses, verdict, chosen, onChoose }: {
  analyses: CaseAnalysis[]; verdict: CaseAnalysis & { run_id: string }; chosen: string; onChoose: (runId: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <section className="panel case-picker">
      {[...investigated(analyses), verdict].map((a) => (
        <button key={a.run_id} type="button" aria-pressed={a.run_id === chosen} onClick={() => onChoose(a.run_id)}>
          <span>{a === verdict ? t("investigation.case_verdict") : <><Name a={a} /><Same a={a} /></>}</span><AnalysisState a={a} />
        </button>
      ))}
    </section>
  );
}

/** Whether a case's investigation still waits for those of its alarms. */
export function waitsForAlarms(run: Investigation): boolean {
  return run.status === "queued" && (run.analyses ?? []).some((a) => a.status === "queued" || a.status === "running");
}

/** The alarms it waits for, by their number. */
export function waitedFor(run: Investigation): string[] {
  return (run.analyses ?? []).filter((a) => a.status === "queued" || a.status === "running").map((a) => a.ref ?? a.title);
}

/** The investigation the analysis page of a case shows by itself: the one going on. */
export function currentAnalysis(run: Investigation): string {
  if (!waitsForAlarms(run)) return run.id;
  const all = investigated(run.analyses!);
  return (all.find((a) => a.status === "running") ?? all.find((a) => a.status === "queued"))!.run_id;
}

function Name({ a }: { a: CaseAnalysis }) {
  return <>{a.ref && <span className="mono">{a.ref}</span>} {a.title}</>;
}

/** The alarms like it, investigated with it. */
function Same({ a }: { a: CaseAnalysis }) {
  const { t } = useTranslation();
  return a.with?.length ? <span className="muted case-same">{t("investigation.case_same", { refs: a.with.join(", ") })}</span> : null;
}

/** Literal keys, so the i18n check sees them. */
function phaseLabel(phase: NonNullable<CaseAnalysis["phase"]>, t: (key: string) => string): string {
  return { classification: t("investigation.phase_classification"), screening: t("investigation.phase_screening"), verdict: t("investigation.phase_verdict") }[phase];
}

/** Where the investigation of an alarm is, while the verdict of its case is made. */
export function AnalysisState({ a }: { a: CaseAnalysis }) {
  const { t } = useTranslation();
  if (a.status === "running") return <span className="with-spinner accent-text"><span className="spinner" aria-hidden="true" />{t("investigation.out_running")}{a.phase && ` · ${phaseLabel(a.phase, t)}`}</span>;
  if (a.status === "queued") return (
    <span className="muted">{a.queue ? t("investigation.out_queued_at", { ...a.queue }) : t("investigation.out_queued")}</span>);
  if (a.status === "here") return <span className="muted">{t("investigation.case_here")}</span>;
  if (a.status === "succeeded" && a.kept) return <span><span className="muted">{t("investigation.case_kept")} · </span>{analysisOutcome(a, t)}</span>;
  if (a.status === "succeeded") return <span>{analysisOutcome(a, t)}</span>;
  return <span className="danger-text">{t(a.error_code === "stopped" ? "investigation.out_stopped" : "investigation.out_failed")}</span>;
}
