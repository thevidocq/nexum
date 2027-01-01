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

type T = (key: string, opts?: Record<string, unknown>) => string;

/** The alarms it waits for, by their number, each with those its analysis stands for: "#1 (with #2), #3". */
export function waitedFor(run: Investigation, t: T): string {
  return (run.analyses ?? []).filter((a) => a.status === "queued" || a.status === "running").map((a) => {
    const ref = a.ref ?? a.title;
    return a.with?.length ? t("investigation.waits_with", { ref, refs: a.with.join(", ") }) : ref;
  }).join(", ");
}

/** The investigation the analysis page of a case shows by itself: the one going on. */
export function currentAnalysis(run: Investigation): string {
  if (!waitsForAlarms(run)) return run.id;
  const all = investigated(run.analyses!);
  return (all.find((a) => a.status === "running") ?? all.find((a) => a.status === "queued"))!.run_id;
}

function Working({ text }: { text: string }) {
  return <span className="with-spinner accent-text"><span className="spinner" aria-hidden="true" />{text}</span>;
}

/** An alarm with no analysis of its own: the one it is assessed with, and whether that goes on. */
export function AssessedWith({ refName, going }: { refName: string; going?: boolean }) {
  const { t } = useTranslation();
  return going ? <Working text={t("investigation.case_with_now", { ref: refName })} /> : <>{t("investigation.case_with", { ref: refName })}</>;
}

/** Where the investigation of an alarm is, while the verdict of its case is made. */
export function AnalysisState({ a }: { a: CaseAnalysis }) {
  const { t } = useTranslation();
  if (a.status === "running") return <Working text={t("investigation.out_running")} />;
  if (a.status === "queued") return (
    <span className="muted">{a.waits_for_room && !a.queue ? t("investigation.activity_limit") : a.queue ? t("investigation.out_queued_at", { ...a.queue }) : t("investigation.out_queued")}</span>);
  if (a.status === "here" && a.going) return <Working text={t("investigation.case_here_now")} />;
  if (a.status === "here") return <span className="muted">{t("investigation.case_here")}</span>;
  if (a.status === "succeeded") return <>{shortOutcome(a, t)}</>;
  return <span className="danger-text">{t(a.error_code === "stopped" ? "investigation.out_stopped" : "investigation.out_failed")}</span>;
}
