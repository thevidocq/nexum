import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { AiRunResult, Analysis, Investigation } from "../../api/types";
import { formatDateTime } from "../../i18n";
import { AnalysisForm, AnalysisHistory } from "./Analyses";
import { useAiRuns, useAnalyses } from "./useAlarmData";

/** Where the assessment stands: the analyst's current analysis and the AI verdict (the latest investigation), then
 *  the analysis fields. The fields are the analyst's; while the analyst has written none, the proposal of an AI
 *  analysis (before 0.4) fills them, marked (AI). The analyses are all here: *New analysis* opens the form in the
 *  section (also from the assistant's *Use in the analysis*, with `draft`), the count opens the earlier ones. */
export function AssessmentSection({ alarmId, canWrite, runs, draft, extra }: {
  alarmId: string; canWrite: boolean; runs?: Investigation[]; draft?: AiRunResult | null; extra?: ReactNode;
}) {
  const { t } = useTranslation();
  const analyses = useAnalyses(alarmId);
  const [writing, setWriting] = useState<{ from: AiRunResult | null } | null>(null);
  const [history, setHistory] = useState(false);
  useEffect(() => { if (draft && canWrite) setWriting({ from: draft }); }, [draft, canWrite]);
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
        {canWrite && !writing && <button type="button" className="link-btn" onClick={() => setWriting({ from: null })}>{t("analysis.new")}</button>}
      </h3>
      {writing && <AnalysisForm key={String(!!writing.from)} alarmId={alarmId} initial={writing.from}
        earlier={!!current} onDone={() => setWriting(null)} />}
      {!writing && <div className="kv-rows">
        <Row label={t("alarm.assessment_analyst")}>
          {current ? <AnalystVerdict analysis={current} count={analyses.data?.length ?? 0} open={history}
            onToggle={() => setHistory((h) => !h)} />
            : <span className="muted">{analyses.data ? t("analysis.none_short") : "…"}</span>}
        </Row>
        {current?.note && <Row label={t("analysis.note")}><span className="muted pre">{current.note}</span></Row>}
        {extra}
        {fields.filter(([, v]) => v).map(([f, v]) => (
          <Row key={f} label={<>{t(`analysis.${f}`)}{fromAi && <span className="ai-mark"> ({t("analysis.ai_mark")})</span>}</>}>
            <span className="pre">{v}</span>
          </Row>
        ))}
      </div>}
      {!writing && history && analyses.data && analyses.data.length > 1 && <AnalysisHistory analyses={analyses.data.slice(1)} />}
    </div>
  );
}

function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
  return <div className="kv-row"><span className="k">{label}</span><span className="v">{children}</span></div>;
}

function AnalystVerdict({ analysis: a, count, open, onToggle }: { analysis: Analysis; count: number; open: boolean;
  onToggle: () => void }) {
  const { t } = useTranslation();
  return (
    <>
      <strong>{a.proposed_outcome ? t(`outcome.${a.proposed_outcome}`) : t("alarm.no_outcome")}</strong>
      <span className="muted"> · {a.author_label}, {formatDateTime(a.created_at)} · </span>
      {count > 1 ? <button type="button" className="link-btn" aria-expanded={open} onClick={onToggle}>
        {open ? t("analysis.hide_earlier") : t("analysis.show_earlier", { count: count - 1 })}</button>
        : <span className="muted">{t("analysis.count", { count })}</span>}
    </>
  );
}

