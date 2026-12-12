import { Fragment, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation, InvestigationStep } from "../../../api/types";
import { Icon } from "../../../components/Icon";
import { formatTime } from "../../../i18n";
import type { InvestigationApi } from "../useInvestigation";
import { StepDetail } from "./StepDetail";
import { questionsByRow, rowSeq, type ScreeningRow } from "./steps";

/** The screening of one run as a table: one row per action of the agent (action, source, objective, result, the
 *  questions it answers, time); the detail opens under the row. Held queries open by themselves, since they wait
 *  for the analyst; a step linked from the verdict opens and scrolls into view. */
export function StepTable({ run, rows, inv, source, canAct, focus }: {
  run: Investigation; rows: ScreeningRow[]; inv: InvestigationApi; source: string; canAct: boolean;
  focus?: { seq: number; at: number };
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState<Set<number>>(() => new Set(rows.filter((r) => r.step.status === "held").map((r) => r.step.seq)));
  const questions = questionsByRow(run, rows);
  useEffect(() => {
    const seq = focus && rowSeq(rows, focus.seq);
    if (seq === undefined) return;
    setOpen((o) => new Set(o).add(seq));
    requestAnimationFrame(() => document.getElementById(`step-${seq}`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
  }, [focus, rows]);
  const toggle = (seq: number) => setOpen((o) => {
    const n = new Set(o);
    if (n.has(seq)) n.delete(seq); else n.add(seq);
    return n;
  });
  if (rows.length === 0) return <div className="empty">{t("investigation.no_steps")}</div>;
  return (
    <table className="tbl step-table">
      <colgroup>
        <col className="c-n" /><col className="c-action" /><col className="c-source" /><col />
        <col className="c-out" /><col className="c-q" /><col className="c-time" />
      </colgroup>
      <thead><tr>
        <th>#</th><th>{t("investigation.col_action")}</th><th>{t("investigation.col_source")}</th>
        <th>{t("investigation.col_objective")}</th><th>{t("investigation.col_result")}</th>
        <th>{t("investigation.col_questions")}</th><th>{t("investigation.col_time")}</th>
      </tr></thead>
      <tbody>
        {rows.map((row) => {
          const s = row.step;
          const isOpen = open.has(s.seq);
          return (
            <Fragment key={s.seq}>
              <tr className={`step-row${isOpen ? " open" : ""}`} data-status={s.status} id={`step-${s.seq}`}
                onClick={() => toggle(s.seq)} aria-expanded={isOpen}>
                <td className="mono muted">{s.seq}</td>
                <td><span className="step-type"><span className="chev"><Icon name="chevron" size={12} /></span>{t(`investigation.action_${action(s)}`)}</span></td>
                <td className="mono step-src">{sourceOf(s, source, t)}</td>
                <td className="step-goal">{objective(s, t)}</td>
                <td>{result(s, t)}</td>
                <td className="mono muted">{(questions.get(s.seq) ?? []).join(", ")}</td>
                <td className="mono muted">{formatTime(s.created_at)}</td>
              </tr>
              {isOpen && (
                <tr className="step-detail-row">
                  <td colSpan={7}><StepDetail run={run} row={row} inv={inv} source={source} canAct={canAct} /></td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

type T = (key: string, opts?: Record<string, unknown>) => string;

function action(s: InvestigationStep): string {
  return s.kind === "query" ? "query" : s.kind === "lookup" ? "lookup" : s.kind === "context" ? "mentis"
    : s.kind === "related" ? "correlation" : "other";
}

function sourceOf(s: InvestigationStep, source: string, t: T): string {
  const d = s.data;
  if (s.kind === "query") return d.tables?.[0] ?? source;
  if (s.kind === "lookup") return d.product ?? d.integration ?? "";
  if (s.kind === "context") return t("investigation.source_mentis");
  if (s.kind === "related") return "Nexum";
  return "";
}

function objective(s: InvestigationStep, t: T): string {
  const d = s.data;
  if (s.kind === "context") return d.final ? t("investigation.mentis_final")
    : d.request ? t("investigation.mentis_request") : d.about_step ? t("investigation.mentis_about", { n: d.about_step }) : d.question ?? "";
  if (s.kind === "related") return t("investigation.related_objective", { value: d.value });
  return d.purpose ?? firstLine(d.query ?? d.text ?? "");
}

function result(s: InvestigationStep, t: T) {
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
  if (s.kind === "related") return <>{t("investigation.alarms_n", { count: d.count ?? 0 })}</>;
  return null;
}

function firstLine(text: string): string {
  const line = text.split("\n").map((l) => l.replace(/^[#>*\-\d.\s]+/, "").trim()).find(Boolean) ?? "";
  return line.length > 160 ? `${line.slice(0, 157)}…` : line;
}
