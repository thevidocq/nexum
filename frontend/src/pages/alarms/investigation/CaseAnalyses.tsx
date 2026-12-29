import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { CaseAnalysis, Investigation } from "../../../api/types";
import { analysisOutcome } from "./StepTable";

/** Every alarm of the case while its verdict is made: where its investigation is, with a link to it. */
export function CaseAnalyses({ analyses }: { analyses: CaseAnalysis[] }) {
  return (
    <ul className="case-analyses">
      {analyses.map((a) => (
        <li key={a.alarm_id}><span><Link to={`/alarms/${a.alarm_id}`}><Name a={a} /></Link><Same a={a} /></span><State a={a} /></li>
      ))}
    </ul>
  );
}

/** The investigations among them: those to count and to open. */
export function investigated(analyses: CaseAnalysis[]): (CaseAnalysis & { run_id: string })[] {
  return analyses.filter((a): a is CaseAnalysis & { run_id: string } => a.run_id !== null);
}

/** The same list on the analysis page, the verdict of the case last: the one chosen is shown under it. */
export function CaseAnalysisPicker({ analyses, verdict, chosen, onChoose }: {
  analyses: CaseAnalysis[]; verdict: CaseAnalysis & { run_id: string }; chosen: string; onChoose: (runId: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <section className="panel case-picker">
      {[...investigated(analyses), verdict].map((a) => (
        <button key={a.run_id} type="button" aria-pressed={a.run_id === chosen} onClick={() => onChoose(a.run_id)}>
          <span>{a === verdict ? t("investigation.case_verdict") : <><Name a={a} /><Same a={a} /></>}</span><State a={a} />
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

function State({ a }: { a: CaseAnalysis }) {
  const { t } = useTranslation();
  if (a.status === "running") return <span className="with-spinner accent-text"><span className="spinner" aria-hidden="true" />{t("investigation.out_running")}</span>;
  if (a.status === "queued") return (
    <span className="muted">{a.queue ? t("investigation.out_queued_at", { ...a.queue }) : t("investigation.out_queued")}</span>);
  if (a.status === "here") return <span className="muted">{t("investigation.case_here")}</span>;
  if (a.status === "succeeded" && a.kept) return <span><span className="muted">{t("investigation.case_kept")} · </span>{analysisOutcome(a, t)}</span>;
  if (a.status === "succeeded") return <span>{analysisOutcome(a, t)}</span>;
  return <span className="danger-text">{t(a.error_code === "stopped" ? "investigation.out_stopped" : "investigation.out_failed")}</span>;
}
