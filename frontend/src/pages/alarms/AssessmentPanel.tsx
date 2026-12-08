import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { AiRun, Analysis } from "../../api/types";
import { formatDateTime } from "../../i18n";
import { percent, useAiRuns, useAnalyses } from "./useAlarmData";

/** Where the assessment stands: the analyst's current analysis and the AI analysis, then the analysis fields.
 *  The fields are the analyst's; while the analyst has written none, the AI's proposal fills them, marked (AI). */
export function AssessmentPanel({ alarmId, canWrite, withAi, onNew, onOpenAnalyses }: {
  alarmId: string; canWrite: boolean; withAi: boolean; onNew: () => void; onOpenAnalyses: () => void;
}) {
  const { t } = useTranslation();
  const analyses = useAnalyses(alarmId);
  const ai = useAiRuns(alarmId, withAi);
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
    <section className="panel">
      <div className="panel-head">{t("alarm.assessment")}
        {canWrite && <span className="ph-right"><button type="button" className="link-btn" onClick={onNew}>{t("analysis.new")}</button></span>}
      </div>
      <div className="kv-rows panel-rows">
        <Row label={t("alarm.assessment_analyst")}>
          {current ? <AnalystVerdict analysis={current} count={analyses.data?.length ?? 0} onOpen={onOpenAnalyses} />
            : <span className="muted">{analyses.data ? t("analysis.none_short") : "…"}</span>}
        </Row>
        {current?.note && <Row label={t("analysis.note")}><span className="muted pre">{current.note}</span></Row>}
        {withAi && (
          <Row label={t("alarm.assessment_ai")}>
            <AiVerdict run={run} canStart={canWrite} starting={ai.start.isPending || ai.busy}
              onStart={() => ai.start.mutate(undefined)} />
          </Row>
        )}
        {fields.filter(([, v]) => v).map(([f, v]) => (
          <Row key={f} label={<>{t(`analysis.${f}`)}{fromAi && <span className="ai-mark"> ({t("analysis.ai_mark")})</span>}</>}>
            <span className="pre">{v}</span>
          </Row>
        ))}
      </div>
    </section>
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

/** The AI analysis in one line: not run (with the action to run it), running, without result (with the reason and
 *  a retry), or its proposed outcome with confidence and time. */
function AiVerdict({ run, canStart, starting, onStart }: { run?: AiRun; canStart: boolean; starting: boolean; onStart: () => void }) {
  const { t } = useTranslation();
  const action = (label: string) => canStart && (
    <> <button type="button" className="link-btn" disabled={starting} onClick={onStart}>{label}</button></>
  );
  if (!run) return <><span className="muted">{t("ai.none_yet_short")}</span>{action(t("ai.run"))}</>;
  if (run.status === "queued" || run.status === "running") {
    return <span className="muted with-spinner"><span className="spinner" aria-hidden="true" />{t("ai.running_short")}</span>;
  }
  if (run.status === "failed") {
    const reason = run.error_code ? t(`errors.${run.error_code}`, { defaultValue: "" }) : "";
    return <><span className="muted">{t("ai.failed_short")}{reason && ` · ${reason}`}</span>{action(t("ai.retry"))}</>;
  }
  const r = run.result;
  return (
    <>
      <strong>{r?.proposed_outcome ? t(`outcome.${r.proposed_outcome}`) : t("alarm.no_outcome")}</strong>
      <span className="muted">
        {r?.confidence != null && <> · {t("ai.confidence")} {percent(r.confidence)}</>}
        {" · "}{formatDateTime(run.finished_at ?? run.created_at)}
      </span>
    </>
  );
}
