import { Fragment } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime, formatTime } from "../../i18n";
import { RunActivity } from "./RunActivity";
import { ClassificationSection } from "./trace/ClassificationSection";
import { sections } from "./trace/phases";
import { RequestSection, TraceSection, VerdictSection } from "./trace/Sections";
import { StepTable } from "./trace/StepTable";
import type { InvestigationApi } from "./useInvestigation";

/** The alarm's investigations, oldest first, one section per phase: the analyst's request, the classification in
 *  a few fields, the screening as a table of steps opening under their row, the verdict in one line. The running
 *  activity (with Stop) and a failed run's Start again close the trace. */
export function InvestigationTrace({ runs, inv, source, canAct, focus }: {
  runs: Investigation[]; // oldest first
  inv: InvestigationApi;
  source: string;
  canAct: boolean;
  focus?: { seq: number; at: number };
}) {
  const { t } = useTranslation();
  const latest = runs[runs.length - 1];
  const all = runs.flatMap((r) => r.steps);
  const queries = all.filter((s) => s.kind === "query" && s.status === "ok").length;
  const context = all.filter((s) => s.kind === "context" || (s.kind === "triage" && s.data.context)).length;
  const busy = latest && (latest.status === "queued" || latest.status === "running");

  return (
    <section className="panel trace-panel">
      <div className="panel-head">{t("investigation.trace_title")}
        <span className="ph-right muted">{t("investigation.trace_counts", { queries, context })}</span></div>
      {runs.map((run) => {
        const isLatest = run.id === latest.id;
        const sec = sections(run);
        const cited = new Map<number, number>();
        for (const e of run.result?.verdict.evidence ?? []) for (const s of e.steps) cited.set(s, e.n);
        return (
          <Fragment key={run.id}>
            {runs.length > 1 && (
              <div className="trace-run">{t(run.question ? "investigation.run_follow_up" : run.trigger === "automatic" ? "investigation.run_automatic"
                : "investigation.run_started", { who: run.requested_label, when: formatDateTime(run.created_at) })}</div>
            )}
            {sec.request.map((s) => <RequestSection key={s.seq} step={s} />)}
            {sec.triage && <ClassificationSection step={sec.triage} context={sec.classificationContext}
              anchor={isLatest ? `step-${sec.triage.seq}` : undefined} />}
            {sec.screening.length > 0 && (
              <TraceSection title={t("investigation.phase_screening")}
                count={t("investigation.steps_n", { count: sec.screening.filter((s) => s.kind !== "context").length })}>
                <StepTable run={run} steps={sec.screening} inv={inv} source={source} canAct={canAct && isLatest}
                  cited={cited} focus={isLatest ? focus : undefined} anchors={isLatest} />
              </TraceSection>
            )}
            {(sec.verdict || sec.enrichment.length > 0) && (
              <VerdictSection step={sec.verdict} enrichment={sec.enrichment} cited={cited} anchors={isLatest} />
            )}
          </Fragment>
        );
      })}
      {busy && (
        <div className="trace-status">
          <RunActivity run={latest} stopping={inv.stop.isPending} onStop={() => inv.stop.mutate(latest)} />
          <ErrorAlert error={inv.stop.error} />
        </div>
      )}
      {latest?.status === "failed" && (
        <div className="trace-status failed">
          <div className="trace-status-line">
            <span>{latest.error_code === "stopped" ? `${latest.error_message} ${t("investigation.stopped")}`
              : `${t("investigation.agent")}: ${t(`errors.${latest.error_code}`, { defaultValue: latest.error_message ?? latest.error_code ?? "" })}`}</span>
            {latest.finished_at && <time className="muted mono">{formatTime(latest.finished_at)}</time>}
            <button className="btn small" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(undefined)}>
              {t("investigation.start_again")}</button>
          </div>
          <ErrorAlert error={inv.start.error} />
        </div>
      )}
    </section>
  );
}
