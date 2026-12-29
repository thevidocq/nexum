import { useTranslation } from "react-i18next";
import type { Investigation, Occurrence } from "../../../api/types";
import { CitationsProvider, citationsOf } from "../../../components/Citations";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import { formatDateTime } from "../../../i18n";
import { RunActivity } from "../RunActivity";
import type { InvestigationApi } from "../useInvestigation";
import { isAnalysed } from "../../cases/analysed";
import type { CaseDetail } from "../../cases/api";
import { VerdictCard } from "../VerdictCard";
import { AnalysisLink } from "../analysis/AnalysisLink";
import { investigated, waitsForAlarms } from "./CaseAnalyses";
import { PlaybooksPanel } from "./PlaybooksPanel";
import { isBusy, runsOf, standingRun } from "./steps";
import { failureText, verdictLabel } from "./StepTable";

/** The AI band under the alarm's title, on every tab: the one place that shows where the investigation stands.
 *  Running: its phases (classification, screening, verdict) with the one spinner, the time and Stop. Of a case
 *  whose alarms have analyses of their own, the two stages: those analyses, then the investigation of the case with its
 *  phases; where each alarm is, the timeline of the overview says. Done: the
 *  verdict to decide on. Failed or stopped: why, and Start again; a follow-up that failed leaves the verdict it was
 *  to continue, with why and Try again. None yet: Start. */
export function InvestigationBand({ alarmId, runs, inv, source, canDecide, canStart, canRunPlaybooks, scope,
  newOccurrences = [], kase, inCase }: {
  alarmId: string; runs: Investigation[]; inv: InvestigationApi; source: string; canDecide: boolean; canStart: boolean;
  canRunPlaybooks: boolean; scope?: string; newOccurrences?: Occurrence[]; kase?: CaseDetail;
  /** On the alarm page: the case the alarm is in. */
  inCase?: CaseDetail;
}) {
  const { t } = useTranslation();
  const latest = standingRun(runs);
  if (inv.list.isLoading) return null;
  if (!latest) {
    if (!canStart) return null;
    return (
      <section className="vband">
        <div className="vband-top vband-start">
          <div className="vband-main">
            <div className="vband-label">{t("investigation.band_title")}</div>
            <div className="muted">{t(kase ? "investigation.none_case" : "investigation.none")}
              {kase && <> {t("cases.analysed_of", { count: kase.alarms.filter((a) => !a.duplicate_of && isAnalysed(a)).length, total: kase.alarm_count })}</>}</div>
          </div>
          <div className="vband-actions">
            <button className="btn primary" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(undefined)}
              title={t("investigation.start")}>
              <Icon name="search" size={15} /> {t("investigation.start_short")}</button>
          </div>
        </div>
        <ErrorAlert error={inv.start.error} />
      </section>
    );
  }
  if (isBusy(latest)) {
    const own = investigated(latest.analyses ?? []);
    const ended = own.filter((a) => a.status === "succeeded" || a.status === "failed").length;
    const waiting = waitsForAlarms(latest);
    const phase = phaseOf(latest);
    // Asked once: the worker takes some seconds to stop it, and a second request would be a second entry in the timeline.
    const stopping = !inv.stop.isError && inv.stop.variables?.id === latest.id;
    // Literal keys, so the i18n check sees them.
    const label: Record<Phase, string> = { classification: t(own.length ? "investigation.case_assessment" : "investigation.phase_classification"),
      screening: t(own.length ? "investigation.case_checks" : "investigation.phase_screening"), verdict: t("investigation.phase_verdict") };
    const phases = (
      <ol className="phases">
        {PHASES.map((p, i) => (
          <li key={p} className={i < PHASES.indexOf(phase) ? "done" : p === phase ? "now" : "wait"}>
            {i < PHASES.indexOf(phase) && <Icon name="check" size={14} />}
            {label[p]}
          </li>
        ))}
      </ol>
    );
    return (
      <section className="vband">
        <div className="vband-top">
          <div className="vband-main">
            <div className="vband-label">{t("investigation.band_title")}
              <span className="sep">·</span>{t("investigation.started_by", { who: latest.requested_label, when: formatDateTime(latest.created_at) })}</div>
            {own.length === 0 ? phases : (
              <dl className="stages">
                <dt className={waiting ? "now" : undefined}>{!waiting && <Icon name="check" size={14} />}{t("investigation.stage_alarms")}</dt>
                <dd>{waiting ? t("investigation.stage_alarms_going", { done: ended, total: own.length })
                  : t(own.every((a) => a.kept) ? "investigation.stage_alarms_acquired" : "investigation.stage_done")}</dd>
                <dt className={waiting ? "wait" : "now"}>{t("investigation.stage_case")}</dt>
                <dd>{waiting ? t("investigation.stage_case_after") : phases}</dd>
              </dl>
            )}
          </div>
          <div className="vband-actions">
            <AnalysisLink alarmId={alarmId} runId={latest.id} caseId={kase?.id} />
            <RunActivity run={latest} waiting={waiting} stopping={stopping} onStop={() => inv.stop.mutate(latest)} />
          </div>
        </div>
        <ErrorAlert error={inv.stop.error} />
      </section>
    );
  }
  if (latest.status !== "succeeded" || !latest.result?.verdict) {
    const stopped = latest.error_code === "stopped";
    // An investigation started by a rejection starts again with its reason.
    const rejection = latest.id === latest.investigation_id ? latest.question ?? undefined : undefined;
    return (
      <section className="vband">
        <div className="vband-top">
          <div className="vband-main">
            <div className="vband-label">{t(stopped ? "investigation.stopped_title" : "investigation.failed_title")}
              {latest.finished_at && <><span className="sep">·</span>{formatDateTime(latest.finished_at)}</>}</div>
            <div>{failureText(latest, t)}</div>
          </div>
          {canStart && (
            <div className="vband-actions">
              <button className="btn" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(rejection)}>
                {t("investigation.start_again")}</button>
            </div>
          )}
        </div>
        <ErrorAlert error={inv.start.error} />
      </section>
    );
  }
  // Occurrences of the series that came after the verdict: noted, not investigated again on their own (the analyst
  // starts the investigation again from *More* when they change the picture).
  // A follow-up that changed the verdict: said in one line, with the verdict before it.
  const v = latest.result.verdict;
  const request = latest.steps.find((x) => x.kind === "request");
  const before = request ? runs.slice(runs.indexOf(latest) + 1).find((r) => (request.data.rejection || r.investigation_id === latest.investigation_id) && r.result?.verdict)
    ?.result?.verdict : undefined;
  const changed = before && (before.outcome !== v.outcome || Math.round(before.confidence * 100) !== Math.round(v.confidence * 100))
    ? t(request?.data.rejection ? "investigation.updated_after_rejection" : "investigation.updated_after_request",
      { who: request?.data.by ?? latest.requested_label, before: verdictLabel(before, t) })
    : undefined;
  const lost = runs[0] !== latest ? runs[0] : undefined;
  const after = newOccurrences.filter((o) => latest.finished_at && o.created_at > latest.finished_at).length;
  return (
    <CitationsProvider citations={citationsOf(runsOf(runs, latest.investigation_id))}>
      <VerdictCard key={`${latest.id}:${latest.version}`} run={latest} inv={inv} source={source} canDecide={canDecide}
        scope={scope} changed={changed} notice={after ? t("investigation.new_occurrences", { count: after }) : undefined}
        kase={kase} inCase={inCase}
        failure={lost && (
          <div className="vband-lost" role="note">
            <div><b>{t(lost.error_code === "stopped" ? "investigation.follow_up_stopped" : "investigation.follow_up_failed")}</b>
              <span className="sep">·</span>{formatDateTime(lost.finished_at)}
              <div>{failureText(lost, t)}</div>
              <div className="muted">{t("investigation.follow_up_text", { text: lost.question })}</div></div>
            {canStart && <button className="btn" type="button" disabled={inv.start.isPending}
              onClick={() => inv.start.mutate(lost.question!)}>{t("investigation.follow_up_again")}</button>}
            <ErrorAlert error={inv.start.error} />
          </div>
        )}
        extra={<PlaybooksPanel alarmId={alarmId} canRun={canRunPlaybooks} />} />
    </CitationsProvider>
  );
}

const PHASES = ["classification", "screening", "verdict"] as const;
type Phase = (typeof PHASES)[number];


/** Where a running investigation is: classifying until the classification is stored (a follow-up has none of its
 *  own), then screening, then the verdict once it is being written. */
function phaseOf(run: Investigation): Phase {
  if (run.steps.some((s) => s.kind === "verdict")) return "verdict";
  if (run.steps.some((s) => s.kind === "triage" && s.status !== "running")) return "screening";
  if (run.id !== run.investigation_id) return "screening";
  return "classification";
}
