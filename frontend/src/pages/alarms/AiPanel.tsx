import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiRun, AiRunResult } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";

/** The latest AI analysis of an alarm: a proposal the analyst can copy into the analysis, never applied by itself. */
export function AiPanel({ alarmId, canRun, onUse }: { alarmId: string; canRun: boolean; onUse: (r: AiRunResult) => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["ai-runs", alarmId],
    queryFn: () => api.get<AiRun[]>(`/api/v1/alarms/${alarmId}/ai-runs`),
    refetchInterval: (query) => (query.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 3000 : false),
  });
  const start = useMutation({
    mutationFn: () => api.post<AiRun>(`/api/v1/alarms/${alarmId}/ai-runs`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ai-runs", alarmId] }),
  });
  const run = q.data?.[0];
  const busy = run && (run.status === "queued" || run.status === "running");
  const r = run?.status === "succeeded" ? run.result : null;
  if (!canRun && !run) return null;

  return (
    <section className="panel ai-result">
      <div className="panel-head">{t("ai.analysis_title")}
        <span className="ph-right">
          {run && <span>{t(`ai.mode_${run.mode}`)} · {t(`ai.trigger_${run.trigger}`)} · {formatDateTime(run.finished_at ?? run.created_at)}</span>}
          {canRun && !busy && (
            <button type="button" className="link-btn" disabled={start.isPending} onClick={() => start.mutate()}>
              {run ? t("ai.run_again") : t("ai.run")}
            </button>
          )}
        </span>
      </div>
      <div className="panel-body stack">
        <ErrorAlert error={q.error ?? start.error} />
        {!run && <span className="muted">{t("ai.none_yet")}</span>}
        {busy && <span className="muted">{t(run.status === "queued" ? "ai.queued" : "ai.running")}</span>}
        {run?.status === "failed" && (
          <div className="alert error">{t(`errors.${run.error_code}`, { defaultValue: run.error_message ?? run.error_code ?? "" })}</div>
        )}
        {r && (
          <>
            <div><h4>{t("analysis.hypothesis")}</h4><p>{r.hypothesis}</p></div>
            {!!r.evidence?.length && (
              <div><h4>{t("analysis.evidence")}</h4>
                <ul>{r.evidence.map((e, i) => <li key={i}>{e.finding}{e.source && <span className="muted"> · {t(`ai.src_${e.source}`, { defaultValue: e.source })}</span>}</li>)}</ul>
              </div>
            )}
            {r.impact && <div><h4>{t("analysis.impact")}</h4><p>{r.impact}</p></div>}
            {r.recommendations && <div><h4>{t("analysis.recommendations")}</h4><p>{r.recommendations}</p></div>}
            <dl className="props">
              <dt>{t("analysis.proposed_outcome")}</dt><dd>{r.proposed_outcome ? t(`outcome.${r.proposed_outcome}`) : "—"}</dd>
              <dt>{t("ai.confidence")}</dt><dd className="mono">{r.confidence == null ? "—" : `${Math.round(r.confidence * 100)}%`}</dd>
              {!!r.steps?.length && <><dt>{t("ai.steps")}</dt><dd>{r.steps.map((s) => t(`ai.tool_${s.tool}`, { defaultValue: s.tool })).join(" → ")}</dd></>}
              {!!r.notes?.length && <><dt>{t("ai.notes")}</dt><dd>{r.notes.map((n) => t(`ai.note_${n}`, { defaultValue: n })).join("; ")}</dd></>}
            </dl>
            {canRun && <div><button type="button" className="btn" onClick={() => onUse(r)}>{t("ai.use_as_draft")}</button>
              <span className="muted" style={{ marginLeft: 10, fontSize: 12 }}>{t("ai.use_hint")}</span></div>}
          </>
        )}
      </div>
    </section>
  );
}
