import { useTranslation } from "react-i18next";
import type { CaseAnalysis, Investigation } from "../../../api/types";
import { shortOutcome } from "../../cases/analysed";

/** The investigations among them: those to count and to open. */
export function investigated(analyses: CaseAnalysis[]): (CaseAnalysis & { run_id: string })[] {
  return analyses.filter((a): a is CaseAnalysis & { run_id: string } => a.run_id !== null);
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

/** Where the investigation of an alarm is, while the verdict of its case is made. */
export function AnalysisState({ a }: { a: CaseAnalysis }) {
  const { t } = useTranslation();
  if (a.status === "running") return <span className="with-spinner accent-text"><span className="spinner" aria-hidden="true" />{t("investigation.out_running")}</span>;
  if (a.status === "queued") return (
    <span className="muted">{a.waits_for_room && !a.queue ? t("investigation.activity_limit") : a.queue ? t("investigation.out_queued_at", { ...a.queue }) : t("investigation.out_queued")}</span>);
  if (a.status === "here") return <span className="muted">{t("investigation.case_here")}</span>;
  if (a.status === "succeeded") return <>{shortOutcome(a, t)}</>;
  return <span className="danger-text">{t(a.error_code === "stopped" ? "investigation.out_stopped" : "investigation.out_failed")}</span>;
}
