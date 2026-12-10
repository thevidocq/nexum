import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { Analysis, Investigation } from "../../api/types";
import { formatDateTime } from "../../i18n";
import { useAiRuns, useAnalyses } from "./useAlarmData";
import { answered } from "./VerdictCard";

/** Where the assessment stands: the analyst's current analysis and the AI verdict (the latest investigation), then
 *  the analysis fields. The fields are the analyst's; while the analyst has written none, the proposal of an AI
 *  analysis (before 0.4) fills them, marked (AI). */
export function AssessmentSection({ alarmId, canWrite, runs, onNew, onOpenAnalyses, onOpenVerdict, extra }: {
  alarmId: string; canWrite: boolean; runs?: Investigation[]; onNew: () => void; onOpenAnalyses: () => void;
  onOpenVerdict: () => void; extra?: ReactNode;
}) {
  const { t } = useTranslation();
  const analyses = useAnalyses(alarmId);
  const ai = useAiRuns(alarmId, !!runs);
  const current = analyses.data?.[0];
  const run = ai.runs.data?.find((r) => r.kind === "analysis");
  const proposal = run?.status === "succeeded" ? run.result : null;

  const fields: [string, string | null | undefined][] = current
    ? [["hypothesis", current.hypothesis], ["impact", current.impact], ["evidence", current.evidence],
       ["recommendations", current.recommendations]]
    : [["hypothesis", proposal?.hypothesis], ["impact", proposal?.impact],
       ["evidence", proposal?.evidence?.map((e) => e.finding).join(" · ")], ["recommendations", proposal?.recommendations]];
  const fromAi = !current && !!proposal;

  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("alarm.assessment")}
        {canWrite && <button type="button" className="link-btn" onClick={onNew}>{t("analysis.new")}</button>}
      </h3>
      <div className="kv-rows">
        <Row label={t("alarm.assessment_analyst")}>
          {current ? <AnalystVerdict analysis={current} count={analyses.data?.length ?? 0} onOpen={onOpenAnalyses} />
            : <span className="muted">{analyses.data ? t("analysis.none_short") : "…"}</span>}
        </Row>
        {current?.note && <Row label={t("analysis.note")}><span className="muted pre">{current.note}</span></Row>}
        {runs && (
          <Row label={t("alarm.assessment_ai_verdict")}><AiVerdict run={runs[0]} onOpen={onOpenVerdict} /></Row>
        )}
        {extra}
        {fields.filter(([, v]) => v).map(([f, v]) => (
          <Row key={f} label={<>{t(`analysis.${f}`)}{fromAi && <span className="ai-mark"> ({t("analysis.ai_mark")})</span>}</>}>
            <span className="pre">{v}</span>
          </Row>
        ))}
      </div>
    </div>
  );
}

function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
  return <div className="kv-row"><span className="k">{label}</span><span className="v">{children}</span></div>;
}

function AnalystVerdict({ analysis: a, count, onOpen }: { analysis: Analysis; count: number; onOpen: () => void }) {
  const { t } = useTranslation();
  return (
    <>
      <strong>{a.proposed_outcome ? t(`outcome.${a.proposed_outcome}`) : t("alarm.no_outcome")}</strong>
      <span className="muted"> · {a.author_label}, {formatDateTime(a.created_at)} · </span>
      <button type="button" className="link-btn" onClick={onOpen}>{t("analysis.count", { count })}</button>
    </>
  );
}

/** The AI verdict in one line: no investigation, in progress, failed, or the latest proposed outcome with its
 *  confidence, the questions answered and the review state; the link opens the verdict. */
function AiVerdict({ run, onOpen }: { run?: Investigation; onOpen: () => void }) {
  const { t } = useTranslation();
  const open = <>{" · "}<button type="button" className="link-btn" onClick={onOpen}>{t("alarm.open_verdict")}</button></>;
  if (!run) return <><span className="muted">{t("investigation.not_investigated")}</span>{open}</>;
  if (run.status === "queued" || run.status === "running") {
    return <><span className="muted with-spinner"><span className="spinner" aria-hidden="true" />{t("investigation.in_progress_title")}</span>{open}</>;
  }
  if (run.status === "failed") return <><span className="muted">{t(run.error_code === "stopped" ? "investigation.stopped_title" : "investigation.failed_title")}</span>{open}</>;
  const v = run.result?.verdict;
  if (!v) return null;
  const total = v.questions?.length ?? 0;
  return (
    <>
      <strong>{v.outcome ? t(`outcome.${v.outcome}`) : t("investigation.undetermined")}</strong>
      <span className="muted">
        {" · "}{t("investigation.confidence", { n: Math.round(v.confidence * 100) })}
        {total > 0 && <>{" · "}{t("investigation.questions_done", { done: answered(v), total })}</>}
        {run.review_state && <>{" · "}{t(`investigation.review_${run.review_state}`)}</>}
      </span>
      {open}
    </>
  );
}
