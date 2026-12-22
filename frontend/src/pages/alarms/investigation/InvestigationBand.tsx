import { useTranslation } from "react-i18next";
import type { Investigation, Occurrence } from "../../../api/types";
import { CitationsProvider, citationsOf } from "../../../components/Citations";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import { formatDateTime } from "../../../i18n";
import { RunActivity } from "../RunActivity";
import type { InvestigationApi } from "../useInvestigation";
import type { CaseDetail } from "../../cases/api";
import { VerdictCard } from "../VerdictCard";
import { PlaybooksPanel } from "./PlaybooksPanel";
import { isBusy, runsOf } from "./steps";
import { failure, verdictLabel } from "./StepTable";

/** The AI band under the alarm's title, on every tab: the one place that shows where the investigation stands.
 *  Running: its phases (classification, screening, verdict) with the one spinner, the time and Stop. Done: the
 *  verdict to decide on. Failed or stopped: why, and Start again. None yet: Start. */
export function InvestigationBand({ alarmId, runs, inv, source, canDecide, canStart, canRunPlaybooks, scope,
  newOccurrences = [], kase }: {
  alarmId: string; runs: Investigation[]; inv: InvestigationApi; source: string; canDecide: boolean; canStart: boolean;
  canRunPlaybooks: boolean; scope?: string; newOccurrences?: Occurrence[]; kase?: CaseDetail;
}) {
  const { t } = useTranslation();
  const latest = runs[0];
  if (inv.list.isLoading) return null;
  if (!latest) {
    if (!canStart) return null;
    return (
      <section className="vband">
        <div className="vband-top vband-start">
          <div className="vband-main">
            <div className="vband-label">{t("investigation.band_title")}</div>
            <div className="muted">{t("investigation.none")}</div>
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
    const phase = phaseOf(latest);
    // Literal keys, so the i18n check sees them.
    const label: Record<Phase, string> = { classification: t("investigation.phase_classification"),
      screening: t("investigation.phase_screening"), verdict: t("investigation.phase_verdict") };
    return (
      <section className="vband">
        <div className="vband-top">
          <div className="vband-main">
            <div className="vband-label">{t("investigation.band_title")}
              <span className="sep">·</span>{t("investigation.started_by", { who: latest.requested_label, when: formatDateTime(latest.created_at) })}</div>
            <ol className="phases">
              {PHASES.map((p, i) => (
                <li key={p} className={i < PHASES.indexOf(phase) ? "done" : p === phase ? "now" : "wait"}>
                  {i < PHASES.indexOf(phase) && <Icon name="check" size={14} />}
                  {label[p]}
                </li>
              ))}
            </ol>
          </div>
          <div className="vband-actions">
            <RunActivity run={latest} stopping={inv.stop.isPending} onStop={() => inv.stop.mutate(latest)} />
          </div>
        </div>
        <ErrorAlert error={inv.stop.error} />
      </section>
    );
  }
  if (latest.status !== "succeeded" || !latest.result?.verdict) {
    const stopped = latest.error_code === "stopped";
    // A follow-up that did not end: the same request can be sent again (a new investigation starts from *More*).
    const request = latest.question;
    const before = request ? runs.find((r) => r.investigation_id === latest.investigation_id && r.result?.verdict)?.result?.verdict : undefined;
    const title = request ? t(stopped ? "investigation.request_stopped_title" : "investigation.request_failed_title")
      : t(stopped ? "investigation.stopped_title" : "investigation.failed_title");
    return (
      <section className="vband">
        <div className="vband-top">
          <div className="vband-main">
            <div className="vband-label">{title}
              {latest.finished_at && <><span className="sep">·</span>{formatDateTime(latest.finished_at)}</>}</div>
            <div>{failure(latest, t)}</div>
            {request && <div className="muted">{t("investigation.request_text", { text: request })}</div>}
            {before && <div className="muted">{t("investigation.verdict_then", { verdict: verdictLabel(before, t) })}</div>}
          </div>
          {canStart && (
            <div className="vband-actions">
              <button className="btn" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(request ?? undefined)}>
                {t(request ? "investigation.request_again" : "investigation.start_again")}</button>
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
  const before = request ? runs.slice(1).find((r) => r.investigation_id === latest.investigation_id && r.result?.verdict)
    ?.result?.verdict : undefined;
  const changed = before && (before.outcome !== v.outcome || Math.round(before.confidence * 100) !== Math.round(v.confidence * 100))
    ? t(request?.data.rejection ? "investigation.updated_after_rejection" : "investigation.updated_after_request",
      { who: request?.data.by ?? latest.requested_label, before: verdictLabel(before, t) })
    : undefined;
  const after = newOccurrences.filter((o) => latest.finished_at && o.created_at > latest.finished_at).length;
  return (
    <CitationsProvider citations={citationsOf(runsOf(runs, latest.investigation_id))}>
      <VerdictCard key={`${latest.id}:${latest.version}`} run={latest} inv={inv} source={source} canDecide={canDecide}
        scope={scope} changed={changed} notice={after ? t("investigation.new_occurrences", { count: after }) : undefined}
        kase={kase}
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
  if (run.steps.some((s) => s.kind === "triage" && s.status !== "running") || run.question) return "screening";
  return "classification";
}
