import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Investigation, Verdict } from "../../../api/types";
import { formatDateTime, formatDuration } from "../../../i18n";
import { Icon } from "../../../components/Icon";
import { ContextNotice } from "./ContextNotice";
import { ModelLine } from "./ModelLine";
import { MentisFailure } from "./StepDetail";
import { CitationsProvider, CitedText, citationsOf } from "../../../components/Citations";
import { Markdown } from "../../../components/Markdown";
import { AnalysisLink } from "../analysis/AnalysisLink";
import type { CaseDetail } from "../../cases/api";
import { activityText } from "../RunActivity";
import type { InvestigationApi } from "../useInvestigation";
import { CaseAlarmLines } from "./CaseAlarmLines";
import { waitedFor, waitsForAlarms } from "./CaseAnalyses";
import { FollowUp } from "./FollowUp";
import { StepTable } from "./StepTable";
import { classificationContext, investigationsOf, isBusy, runsOf, screeningParts, standingRun } from "./steps";

/** How the AI reached its verdict, one run at a time (the latest by default, earlier ones from the selector), in
 *  the order of the work: 1 classification, 2 screening, then on a case page the chain of its alarms, and the
 *  analyst's follow-up request. The verdict itself is in the band above the tabs, never repeated here. */
export function InvestigationTab({ alarmId, runs, inv, source, canAct, focus, kase }: {
  alarmId: string;
  runs: Investigation[]; // newest first
  inv: InvestigationApi; source: string; canAct: boolean; focus?: { seq: number; at: number }; kase?: CaseDetail;
}) {
  const { t } = useTranslation();
  const latest = runs[0];
  // One investigation at a time: its first run and the analyst's follow-ups, as one. The selector lists the
  // investigations (starting again begins a new one); a follow-up is never a version of its own.
  // The alarm's own analysis made for the case's verdict is in the list of *Show analysis*, not another investigation.
  const ownParts = new Set(runs.flatMap((r) => (r.analyses ?? []).map((a) => a.run_id)));
  const investigations = investigationsOf(runs).filter((r) => !ownParts.has(r.id));
  const [selected, setSelected] = useState<string | undefined>(latest?.investigation_id);
  // A new investigation is shown as soon as it exists; a link from the verdict shows the latest.
  useEffect(() => setSelected(latest?.investigation_id), [latest?.investigation_id, focus]);
  const id = investigations.some((r) => r.id === selected) ? selected! : latest?.investigation_id;
  const group = id ? runsOf(runs, id) : [];
  const run = group[0];
  const last = group[group.length - 1];
  // A follow-up that failed leaves the answers and the evidence of the verdict before it.
  const settled = standingRun([...group].reverse());
  if (!run) return <section className="panel"><div className="empty">{t("investigation.none")}</div></section>;
  const parts = screeningParts(group);
  const steps = parts.reduce((n, p) => n + p.rows.length, 0);
  // The screening starts once the classification is final.
  const classifying = isBusy(run) && !run.steps.some((s) => s.kind === "triage" && s.status === "ok");
  const chain = kase?.alarms.filter((a) => !a.duplicate_of) ?? [];
  return (
    <CitationsProvider citations={citationsOf(group)}>
    <div className="investigation">
      <div className="inv-trace">
        <div className="inv-run-head">
          {isBusy(last) ? t("investigation.run_in_progress") : t("investigation.run_of", { when: formatDateTime(run.created_at) })}
          {!isBusy(last) && duration(group) !== null && <span className="muted inv-duration">{t("investigation.duration", { time: formatDuration(duration(group)) })}</span>}
          <span className="muted inv-by">{run.trigger === "automatic" ? t("investigation.started_automatically")
            : run.trigger === "case" ? t("investigation.started_for_case") : run.requested_label}</span>
          <span className="ph-right">
            {investigations.length > 1 && (
              <select className="input run-select" value={run.id} onChange={(e) => setSelected(e.target.value)}
                aria-label={t("investigation.run_select")}>
                {investigations.map((r, i) => (
                  <option key={r.id} value={r.id}>{runLabel(t, r, investigations.length - i, investigations.length)}</option>
                ))}
              </select>
            )}
            {(isBusy(last) || group.some((r) => r.steps.length > 0)) &&
              <AnalysisLink alarmId={alarmId} runId={(isBusy(last) || last.steps.length > 0 ? last : settled ?? last).id} caseId={kase?.id} fromTab />}
          </span>
        </div>
        {/* A run that ended before its first step (no credit, provider down): the reason is in the band; no
            empty sections. */}
        {group.length === 1 && !isBusy(run) && run.steps.length === 0 ? (
          <section className="panel"><p className="muted inv-empty">{t("investigation.stopped_before_classification")}</p></section>
        ) : <>
          <Classification run={run} verdict={settled?.result?.verdict} checking={isBusy(last)} />
          <section className="panel inv-sec">
            <h3 className="inv-h"><span className="inv-h-l"><b className="inv-phase">{t("investigation.phase_screening")}</b>
              {!classifying && settled?.status === "succeeded" && <PhaseMark state="done" />}</span>
              {!classifying && <span>{t("investigation.steps_count", { count: steps })}</span>}</h3>
            <ContextNotice result={(settled ?? last).result} full />
            {classifying ? <p className="muted">{t("investigation.screening_after_classification")}</p>
              : <StepTable key={run.id} parts={parts} verdictRun={settled ?? last} inv={inv} source={source}
                canAct={canAct && last.id === latest.id} focus={last.id === latest.id ? focus : undefined} />}
            {!classifying && <ModelLine runs={group} />}
          </section>
        </>}
        {kase && chain.length > 1 && (
          <section className="panel inv-sec">
            <h3 className="inv-h">{t("investigation.chain_title")}<span>{chain.length}</span></h3>
            <ol className="inv-chain">
              {chain.map((a) => (
                <li key={a.id}>
                  <span className="mono muted">{formatDateTime(a.first_event_at)}</span>
                  <Link className="mono" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link>
                  <span className="inv-chain-title">{a.title}</span>
                  <span className="muted">{a.role ?? "—"}</span>
                </li>
              ))}
            </ol>
          </section>
        )}
      </div>
      {/* A follow-up builds on an investigation; one that failed without a verdict starts again from the band. */}
      {canAct && (latest.status !== "failed" || !!standingRun(runs)?.result?.verdict) && <FollowUp inv={inv} busy={isBusy(latest)} />}
    </div>
    </CitationsProvider>
  );
}

/** 1 · Classification of this run: hypothesis and rationale (one reasoning that already uses what the organization
 *  knows, citing it [1], [2]), the questions to answer with, once the verdict is in, how each was answered, and the
 *  sources cited. A follow-up has none of its own. */
function Classification({ run, verdict, checking }: { run: Investigation; verdict?: Verdict; checking: boolean }) {
  const { t } = useTranslation();
  const step = run.steps.find((s) => s.kind === "triage");
  const title = <b className="inv-phase">{t("investigation.phase_classification")}</b>;
  if (!step) {
    // The model's first reading is on its way, or waits for the case's other alarms: the section is there from the start.
    return isBusy(run) ? (
      <section className="panel inv-sec">
        <h3 className="inv-h">{title}</h3>
        <p className="muted with-spinner"><span className="spinner" aria-hidden="true" />{waitsForAlarms(run)
          ? t("investigation.waits_for", { refs: waitedFor(run).join(", ") }) : activityText(run, t)}</p>
      </section>
    ) : null;
  }
  const d = step.data;
  const mentis = classificationContext(run, step);
  const questions: string[] = d.questions ?? [];
  // The first reading, shown while Mentis is asked; the final classification takes its place.
  const provisional = step.status === "running";
  return (
    <section className="panel inv-sec">
      <h3 className="inv-h"><span className="inv-h-l">{title}<ClassificationMark provisional={provisional} checking={checking || !verdict} /></span>
        <span>{formatDateTime(step.created_at)}</span></h3>

      {mentis?.error_code && (
        <div className="ctx-warn inv-ctx" role="note"><Icon name="alert-triangle" size={14} />
          <div><p>{t("investigation.mentis_unanswered_classification")}{" "}
            <MentisFailure code={mentis.error_code} detail={mentis.error_detail} plain /></p></div></div>
      )}
      <div className="kv-rows">
        {d.hypothesis && <div className="kv-row"><span className="k">{t("investigation.kv_hypothesis")}</span><span className="v md-inline"><Markdown text={d.hypothesis} /></span></div>}
        {d.alarms?.length > 0 ? <div className="kv-row"><span className="k">{t("investigation.kv_rationale")}</span><span className="v md-inline"><CaseAlarmLines alarms={d.alarms} /></span></div>
          : d.rationale && <div className="kv-row"><span className="k">{t("investigation.kv_rationale")}</span><span className="v md-inline"><Markdown text={d.rationale} /></span></div>}
        {questions.length > 0 && (
          <div className="kv-row"><span className="k">{t("investigation.kv_questions")}</span>
            <span className="v"><ol className="inv-questions">{questions.map((q, i) => {
              const a = verdict?.questions?.[i];
              return (
                <li key={i}>{q}
                  {a && <div className={`qa-a ${a.status}`}><span className="q-status">{t(`investigation.q_${a.status}`)}</span>
                    {a.answer && <><span className="sep">·</span><CitedText text={a.answer} /></>}</div>}
                </li>
              );
            })}</ol></span></div>
        )}
        {mentis?.answer && <MentisSources mentis={mentis} />}
      </div>
      <ModelLine runs={[run]} />
    </section>
  );
}

type T = (key: string, opts?: Record<string, unknown>) => string;

function runLabel(t: T, run: Investigation, n: number, total: number): string {
  return t("investigation.run_label", { n, total, when: formatDateTime(run.created_at) });
}

/** How long the investigation worked, from each run's start to its end, follow-ups added (the time in the queue and
 *  between requests is not counted); none when no run has both times. */
function duration(group: Investigation[]): number | null {
  const timed = group.filter((r) => r.started_at && r.finished_at);
  return timed.length ? timed.reduce((n, r) => n + (Date.parse(r.finished_at!) - Date.parse(r.started_at!)), 0) : null;
}

/** How far a phase is, as in Mentis's chat: a green check when it is done, a warning triangle while the
 *  classification is provisional (the first reading, before Mentis's knowledge). */
function PhaseMark({ state }: { state: "done" | "provisional" }) {
  const { t } = useTranslation();
  return state === "done"
    ? <span className="phase-mark ok" title={t("investigation.phase_done")}><Icon name="check-circle" size={15} /></span>
    : <span className="phase-mark warn"><Icon name="alert-triangle" size={15} />{t("investigation.provisional")}</span>;
}

/** Where the classification stands: provisional (its first reading, before Mentis), under check while the screening
 *  runs, done once the verdict has answered its questions. A follow-up puts it back under check. What the verdict
 *  changed (category, severity) is said in the verdict band. */
function ClassificationMark({ provisional, checking }: { provisional: boolean; checking: boolean }) {
  const { t } = useTranslation();
  if (provisional) return <PhaseMark state="provisional" />;
  if (checking) return <span className="phase-mark info"><Icon name="clock" size={15} />{t("investigation.cls_checking")}</span>;
  return <span className="phase-mark ok"><Icon name="check-circle" size={15} />{t("investigation.cls_done")}</span>;
}

/** What Mentis gave the classification: its sources, or that it cited none; its answer readable on demand. */
function MentisSources({ mentis }: { mentis: { answer?: string | null; sources?: string[] } }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const sources = mentis.sources ?? [];
  return (
    <div className="kv-row"><span className="k">{t("investigation.kv_sources")}</span>
      <span className="v">
        {sources.length > 0
          ? <ul className="inv-sources">{sources.map((s) => <li key={s}><CitedText text={s} /></li>)}</ul>
          : <span className="muted">{t("investigation.mentis_no_sources")}</span>}
        <button type="button" className="link-btn mentis-toggle" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? t("investigation.mentis_answer_hide") : t("investigation.mentis_answer_show")}</button>
        {open && <div className="mentis-answer md"><Markdown text={mentis.answer ?? ""} /></div>}
      </span></div>
  );
}

