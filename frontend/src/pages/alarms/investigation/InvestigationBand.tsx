import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Investigation, Occurrence } from "../../../api/types";
import { CitationsProvider, citationsOf } from "../../../components/Citations";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import { formatDateTime } from "../../../i18n";
import { RunActivity } from "../RunActivity";
import type { InvestigationApi } from "../useInvestigation";
import { analysedOf, isAnalysed } from "../../cases/analysed";
import type { CaseDetail } from "../../cases/api";
import { VerdictCard } from "../VerdictCard";
import { AnalysisLink } from "../analysis/AnalysisLink";
import { investigated, waitsForAlarms } from "./CaseAnalyses";
import { caseGoing } from "./useStartAlarm";
import { PlaybooksPanel } from "./PlaybooksPanel";
import { isBusy, runsOf, standingRun } from "./steps";
import { failureText, verdictLabel } from "./StepTable";

/** The AI band under the alarm's title, on every tab: the one place that shows where the investigation stands.
 *  Running: what is being analysed (the alarms of the case, the case, the alarm) and, under it, how far it is: how many
 *  alarms are done, or the phases (classification, screening, verdict), the same for a case and an alarm; with the one
 *  spinner, the time and Stop. Where each alarm is, the timeline of the overview says. Done: the
 *  verdict to decide on. Failed or stopped: why, and Start again; a follow-up that failed leaves the verdict it was
 *  to continue, with why and Try again. None yet: Start. */
export function InvestigationBand({ alarmId, runs, inv, source, canDecide, canStart, canRunPlaybooks, scope,
  newOccurrences = [], kase, inCase, onStart }: {
  alarmId: string; runs: Investigation[]; inv: InvestigationApi; source: string; canDecide: boolean; canStart: boolean;
  canRunPlaybooks: boolean; scope?: string; newOccurrences?: Occurrence[]; kase?: CaseDetail;
  /** On the alarm page: the case the alarm is in. */
  inCase?: CaseDetail;
  /** A new analysis: of an alarm in a case it asks first whether to analyse the case. None while
   *  that case is being read. */
  onStart?: () => void;
}) {
  const { t } = useTranslation();
  const latest = standingRun(runs);
  if (inv.list.isLoading) return null;
  if (!latest) {
    if (caseGoing(inCase)) return (
      <section className="vband">
        <div className="vband-top">
          <div className="vband-main">
            <div className="vband-label">{t("investigation.band_title")}</div>
            <div className="muted">{t("investigation.in_case_going")} <Link className="mono" to={`/cases/${inCase!.id}`}>{inCase!.ref}</Link></div>
          </div>
        </div>
      </section>
    );
    if (!canStart) return null;
    const real = (kase?.alarms ?? []).filter((a) => !a.duplicate_of);
    return (
      <section className="vband">
        <div className="vband-top vband-start">
          <div className="vband-main">
            <div className="vband-label">{t("investigation.band_title")}</div>
            <div className="muted">{t(kase ? "investigation.none_case" : "investigation.none")}
              {kase && <> {t("cases.analysed_of", { done: real.filter(isAnalysed).length, total: real.length })}</>}</div>
          </div>
          <div className="vband-actions">
            <button className="btn primary" type="button" disabled={inv.start.isPending || !onStart} onClick={onStart}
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
    const waiting = waitsForAlarms(latest);
    const alarms = (kase ?? inCase)?.alarms;
    const phase = phaseOf(latest);
    // Asked once: the worker takes some seconds to stop it, and a second request would be a second entry in the timeline.
    const stopping = !inv.stop.isError && inv.stop.variables?.id === latest.id;
    // Literal keys, so the i18n check sees them.
    const label: Record<Phase, string> = { classification: t("investigation.phase_classification"),
      screening: t("investigation.phase_screening"), verdict: t("investigation.phase_verdict") };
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
            <div className="vband-what">{t(waiting ? "investigation.what_alarms" : kase || own.length ? "investigation.what_case" : "investigation.what_alarm")}</div>
            {!waiting ? phases : alarms && <div className="muted">{t("investigation.what_alarms_done", { ...analysedOf(alarms, own) })}</div>}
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
          {canStart && !caseGoing(inCase) && (
            <div className="vband-actions">
              <button className="btn" type="button" disabled={inv.start.isPending || !onStart} onClick={() => (rejection ? inv.start.mutate(rejection) : onStart?.())}>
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
