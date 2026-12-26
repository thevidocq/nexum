import { CitedText } from "../../../components/Citations";
import { Fragment, useEffect, useState, useRef } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation, InvestigationStep, Verdict } from "../../../api/types";
import { Icon } from "../../../components/Icon";
import { formatTime } from "../../../i18n";
import type { InvestigationApi } from "../useInvestigation";
import { StepDetail } from "./StepDetail";
import { evidenceByRow, isFailedFollowUp, questionsByRow, requestAnswer, rowSeq, type ScreeningPart } from "./steps";

/** The screening of one investigation as one table: one row per action of the agent (action, source, objective,
 *  result, the questions it answers, time), and each analyst's request as a row of its own, marked, before the
 *  actions that answer it; the detail opens under the row. Held queries open by themselves, since they wait for the
 *  analyst; a step linked from the verdict opens and scrolls into view. `verdictRun`: the run whose verdict maps the
 *  questions to the rows (the latest). */
export function StepTable({ parts, verdictRun, inv, source, canAct, focus }: {
  parts: ScreeningPart[]; verdictRun: Investigation; inv: InvestigationApi; source: string; canAct: boolean;
  focus?: { seq: number; at: number };
}) {
  const { t } = useTranslation();
  const latest = [...parts].reverse().find((p) => !isFailedFollowUp(p.run))?.run;
  const key = (p: ScreeningPart, seq: number | null) => `${p.run.id}:${seq}`;
  const [open, setOpen] = useState<Set<string>>(() => new Set(parts.flatMap((p) =>
    p.rows.filter((r) => r.step.status === "held").map((r) => key(p, r.step.seq)))));
  const all = parts.flatMap((p) => p.rows);
  const questions = questionsByRow(verdictRun, all);
  const evidence = evidenceByRow(verdictRun, all);
  // Once per click in the attack graph (focus.at): a re-render while a run polls never reopens or scrolls again.
  const partsRef = useRef(parts);
  partsRef.current = parts;
  useEffect(() => {
    if (!focus) return;
    const parts = partsRef.current;
    const p = [...parts].reverse().find((x) => rowSeq(x.rows, focus.seq) !== undefined);
    const seq = p && rowSeq(p.rows, focus.seq);
    if (!p || seq === undefined) return;
    setOpen((o) => new Set(o).add(key(p, seq)));
    requestAnimationFrame(() => document.getElementById(`step-${seq + p.offset}`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
  }, [focus?.at]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = (k: string) => setOpen((o) => {
    const n = new Set(o);
    if (n.has(k)) n.delete(k); else n.add(k);
    return n;
  });
  if (all.length === 0 && !parts.some((p) => p.request)) return <div className="empty">{t("investigation.no_steps")}</div>;
  let stripe = 0;
  return (
    <div className="step-wrap">
    <table className="tbl step-table">
      <colgroup>
        <col className="c-n" /><col className="c-action" /><col className="c-source" /><col />
        <col className="c-out" /><col className="c-q" /><col className="c-time" />
      </colgroup>
      <thead><tr>
        <th>#</th><th>{t("investigation.col_action")}</th><th>{t("investigation.col_source")}</th>
        <th>{t("investigation.col_objective")}</th><th>{t("investigation.col_result")}</th>
        <th>{t("investigation.col_in_verdict")}</th><th>{t("investigation.col_time")}</th>
      </tr></thead>
      <tbody>
        {/* Alternate rows have a shade (a step's detail takes its row's): steps open next to each other stay apart. */}
        {parts.map((p) => (
          <Fragment key={p.run.id}>
            {p.request && (() => {
              const r = p.request;
              const k = key(p, r.seq);
              const isOpen = open.has(k);
              const answer = r.data.rejection ? null : requestAnswer(verdictRun, r.data.text ?? "");
              const alt = stripe++ % 2 === 1 ? " alt" : "";
              return (
                <Fragment>
                  <tr className={`step-row request-row${alt}${isOpen ? " open" : ""}`} onClick={() => toggle(k)} aria-expanded={isOpen}>
                    <td className="mono muted">{r.seq === null ? "" : r.seq + p.offset}</td>
                    <td><span className="step-type"><span className="chev"><Icon name="chevron" size={12} /></span>
                      {t(r.data.rejection ? "investigation.action_rejection" : "investigation.action_request")}</span></td>
                    <td className="step-src">{r.data.by}</td>
                    <td className="step-goal">{r.data.text}</td>
                    <td>{requestState(p.run, t)}</td>
                    <td className="mono muted">{answer ? `Q${answer.n}` : ""}</td>
                    <td className="mono muted">{formatTime(r.created_at)}</td>
                  </tr>
                  {isOpen && (
                    <tr className={`step-detail-row${alt}`}><td colSpan={7}>
                      <div className="step-detail">
                        <div className="step-reason"><span className="step-label">{t(r.data.rejection
                          ? "investigation.rejected_request_by" : "investigation.request_by", { who: r.data.by })}</span>{r.data.text}
                          {answer && <div className={`qa-a ${answer.status}`}><span className="q-status">{t(`investigation.q_${answer.status}`)}</span>
                            {answer.answer && <><span className="sep">·</span><CitedText text={answer.answer} /></>}</div>}</div>
                        {p.run.status === "failed" && <div className="danger-text">{failureText(p.run, t)}</div>}
                        {p.before && <div className="hint">{t("investigation.verdict_then", { verdict: verdictLabel(p.before, t) })}</div>}
                      </div>
                    </td></tr>
                  )}
                </Fragment>
              );
            })()}
            {p.rows.map((row) => {
              const s = row.step;
              const n = s.seq + p.offset;
              const k = key(p, s.seq);
              const isOpen = open.has(k);
              const alt = stripe++ % 2 === 1 ? " alt" : "";
              return (
                <Fragment key={k}>
                  <tr className={`step-row${alt}${isOpen ? " open" : ""}`} data-status={s.status} id={`step-${n}`}
                    onClick={() => toggle(k)} aria-expanded={isOpen}>
                    <td className="mono muted">{n}</td>
                    <td><span className="step-type"><span className="chev"><Icon name="chevron" size={12} /></span>{t(`investigation.action_${action(s)}`)}</span></td>
                    <td className="mono step-src">{sourceOf(s, source, t)}</td>
                    <td className="step-goal">{objective(s, t)}</td>
                    <td>{result(s, t)}</td>
                    <td className="mono muted">{verdictRefs(questions.get(s.seq), evidence.get(s.seq))}</td>
                    <td className="mono muted">{formatTime(s.created_at)}</td>
                  </tr>
                  {isOpen && (
                    <tr className={`step-detail-row${alt}`}>
                      <td colSpan={7}><StepDetail run={p.run} row={row} evidence={evidence.get(s.seq) ?? []} inv={inv} source={source} canAct={canAct && p.run.id === latest?.id} /></td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </Fragment>
        ))}
      </tbody>
    </table>
    </div>
  );
}

/** Where the follow-up of a request stands, until its verdict answers it. */
function requestState(run: Investigation, t: T) {
  if (run.status === "queued") return <span className="muted">{t("investigation.out_queued")}</span>;
  if (run.status === "running") return <span className="muted">{t("investigation.out_running")}</span>;
  if (run.status === "failed") return <span className="danger-text">{t(run.error_code === "stopped" ? "investigation.out_stopped" : "investigation.out_failed")}</span>;
  return null;
}

/** Why a run did not get to its verdict. */
export function failureText(run: Investigation, t: T): string {
  if (run.error_code === "internal_error")
    return `${t("errors.internal_error")} ${t("investigation.failure_code", { code: `${run.error_message ?? "internal_error"} · ${run.id.slice(0, 8)}` })}`;
  return run.error_code === "stopped" ? t("investigation.stopped_by", { who: run.error_message ?? "" })
    : t(`errors.${run.error_code}`, { defaultValue: run.error_message ?? run.error_code ?? "" });
}

/** A verdict in short: outcome and confidence. */
export function verdictLabel(v: Verdict, t: T): string {
  return `${v.outcome ? t(`outcome.${v.outcome}`) : t("investigation.undetermined")} · ${Math.round(v.confidence * 100)}%`;
}

/** What the investigation of another alarm of the case concluded: outcome and confidence. */
export function analysisOutcome(a: { outcome?: string | null; confidence?: number | null }, t: T): string {
  return `${a.outcome ? t(`outcome.${a.outcome}`) : t("investigation.undetermined")} · ${Math.round((a.confidence ?? 0) * 100)}%`;
}

type T = (key: string, opts?: Record<string, unknown>) => string;

function action(s: InvestigationStep): string {
  return s.kind === "query" ? "query" : s.kind === "lookup" ? "lookup" : s.kind === "context" ? "mentis"
    : s.kind === "related" ? "correlation" : s.kind === "analysis" ? "analysis" : s.data.guidance ? "guidance" : "other";
}

function sourceOf(s: InvestigationStep, source: string, t: T): string {
  const d = s.data;
  if (s.kind === "query") return d.tables?.[0] ?? source;
  if (s.kind === "lookup") return d.product ?? d.integration ?? "";
  if (s.kind === "context") return t("investigation.source_mentis");
  if (s.kind === "analysis") return d.ref ?? "";
  if (s.kind === "related" || s.data.guidance) return "Nexum";
  return "";
}

/** What a step was for, in one line. */
export function objective(s: InvestigationStep, t: T): string {
  const d = s.data;
  if (s.kind === "context") return d.final ? t("investigation.mentis_final")
    : d.request ? t("investigation.mentis_request") : d.about_step ? t("investigation.mentis_about", { n: d.about_step }) : d.question ?? "";
  if (s.kind === "related") return t("investigation.related_objective", { value: d.value });
  if (s.kind === "analysis") return d.title;
  if (d.guidance) return t(`category.${d.guidance}`);
  return d.purpose ?? firstLine(d.query ?? d.text ?? "");
}

/** What a step found, in a few words. */
export function result(s: InvestigationStep, t: T) {
  const d = s.data;
  if (s.status === "running") return <span className="muted">{t("investigation.out_running")}</span>;
  if (s.status === "held") return <span className="warn-text">{t("investigation.out_held")}</span>;
  if (s.status === "dismissed") return <span className="muted">{t("investigation.out_dismissed")}</span>;
  if (s.status === "refused") return <span className="danger-text">{t("investigation.out_refused")}</span>;
  if (s.status === "failed") return <span className="danger-text">{t("investigation.out_failed")}</span>;
  if (s.kind === "query") return <>{t("investigation.rows", { count: d.row_count ?? 0 })}{d.truncated ? ` · ${t("investigation.truncated")}` : ""}</>;
  if (s.kind === "lookup") return d.error ? <span className="danger-text">{t("investigation.out_failed")}</span>
    : <>{t("investigation.found", { count: d.records?.length ?? 0 })}</>;
  if (s.kind === "context") return <>{d.answer ? t("investigation.mentis_sources", { count: d.sources?.length ?? 0 }) : t("investigation.no_answer")}</>;
  if (s.kind === "analysis") return <>{analysisOutcome(d, t)}</>;
  if (s.kind === "related") return <>{t("investigation.alarms_n", { count: d.count ?? 0 })}</>;
  return null;
}

function firstLine(text: string): string {
  const line = text.split("\n").map((l) => l.replace(/^[#>*\-\d.\s]+/, "").trim()).find(Boolean) ?? "";
  return line.length > 160 ? `${line.slice(0, 157)}…` : line;
}

/** What the verdict takes from a step, on one line: the questions it answers, then its evidence ("Q1, Q4 · E2"). */
function verdictRefs(questions: string[] = [], evidence: { n: number }[] = []): string {
  const ev = evidence.map((e) => `E${e.n}`).join(", ");
  return [questions.join(", "), ev].filter(Boolean).join(" · ");
}
