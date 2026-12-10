import { useTranslation } from "react-i18next";
import type { Investigation } from "../../../api/types";
import { ErrorAlert } from "../../../components/Feedback";
import { formatDateTime, formatTime } from "../../../i18n";
import { RunActivity } from "../RunActivity";
import type { InvestigationApi } from "../useInvestigation";

/** The verdict tab while an investigation goes on: what it is doing now (with Stop), the questions it has to
 *  answer, and the previous verdict if there is one. The model answers the questions with the verdict, so until
 *  then they are all being verified. */
export function RunCard({ run, previous, inv, onOpenPrevious }: {
  run: Investigation; previous?: Investigation; inv: InvestigationApi; onOpenPrevious: () => void;
}) {
  const { t } = useTranslation();
  const questions = pendingQuestions(run, previous);
  return (
    <section className="panel verdict-card">
      <div className="panel-head">{t("investigation.in_progress_title")}
        <span className="ph-right muted">{t("investigation.started_by", { who: run.requested_label, when: formatTime(run.created_at) })}</span></div>
      <div className="run-card-activity">
        <RunActivity run={run} stopping={inv.stop.isPending} onStop={() => inv.stop.mutate(run)} />
        <ErrorAlert error={inv.stop.error} />
      </div>
      {questions.length > 0 && (
        <section className="verdict-sec">
          <div className="verdict-sec-head">{t("investigation.questions_title")}
            <span className="count">{t("investigation.questions_pending", { count: questions.length })}</span></div>
          <div className="q-list">
            {questions.map((q, i) => (
              <div key={i} className="q-item">
                <span className="mono muted">Q{i + 1}</span>
                <div>{q.by && <span className="qa-src">{t("investigation.q_by_analyst", { who: q.by })}</span>}{q.text}</div>
                <span className="muted">{t("investigation.q_verifying")}</span>
              </div>
            ))}
          </div>
        </section>
      )}
      {previous?.result && (
        <div className="previous-verdict">
          <span className="muted">{t("investigation.previous_verdict", { when: formatDateTime(previous.finished_at ?? previous.created_at) })}</span>{" "}
          {previous.result.verdict.outcome ? t(`outcome.${previous.result.verdict.outcome}`) : t("investigation.undetermined")}
          {" · "}{t("investigation.confidence", { n: Math.round(previous.result.verdict.confidence * 100) })}
          {" · "}<button type="button" className="link-btn" onClick={onOpenPrevious}>{t("investigation.open_screening")}</button>
        </div>
      )}
    </section>
  );
}

/** The questions the running investigation has to answer: its own classification's, or for a follow-up the
 *  previous verdict's and the analyst's request. */
function pendingQuestions(run: Investigation, previous?: Investigation): { text: string; by?: string | null }[] {
  const triage = run.steps.find((s) => s.kind === "triage");
  if (triage) return (triage.data.questions ?? []).map((q: string) => ({ text: q }));
  const out = (previous?.result?.verdict.questions ?? []).map((q) => ({ text: q.question, by: q.source === "analyst" ? q.by : null }));
  if (run.question) out.push({ text: run.question, by: run.requested_label });
  return out;
}

/** The verdict tab after a run failed, was stopped or was interrupted: why, and the action to start it again. */
export function FailedCard({ run, inv }: { run: Investigation; inv: InvestigationApi }) {
  const { t } = useTranslation();
  const stopped = run.error_code === "stopped";
  return (
    <section className="panel verdict-card">
      <div className="panel-head">{t(stopped ? "investigation.stopped_title" : "investigation.failed_title")}
        {run.finished_at && <span className="ph-right muted">{formatDateTime(run.finished_at)}</span>}</div>
      <div className="failed-body">
        <span>{stopped ? t("investigation.stopped_by", { who: run.error_message ?? "" })
          : t(`errors.${run.error_code}`, { defaultValue: run.error_message ?? run.error_code ?? "" })}</span>
        <button className="btn small" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(undefined)}>
          {t("investigation.start_again")}</button>
      </div>
      <ErrorAlert error={inv.start.error} />
    </section>
  );
}
