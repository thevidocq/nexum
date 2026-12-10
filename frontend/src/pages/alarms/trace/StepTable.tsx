import { Fragment, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation, InvestigationStep } from "../../../api/types";
import { Icon } from "../../../components/Icon";
import { formatTime } from "../../../i18n";
import type { InvestigationApi } from "../useInvestigation";
import { StepDetail } from "./StepDetail";

/** 2 · Screening as a table: one row per step (type, objective, outcome, time), the detail opening under the row.
 *  Held queries open by themselves, since they wait for the analyst; a step cited as evidence opens and scrolls into
 *  view when the verdict links to it (a Mentis consultation opens the row it belongs to). */
export function StepTable({ run, steps, inv, source, canAct, cited, focus, anchors }: {
  run: Investigation; steps: InvestigationStep[]; inv: InvestigationApi; source: string; canAct: boolean;
  cited: Map<number, number>; focus?: { seq: number; at: number }; anchors: boolean;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState<Set<number>>(() => new Set(steps.filter((s) => s.status === "held").map((s) => s.seq)));
  useEffect(() => {
    if (!focus || !steps.some((x) => x.seq === focus.seq)) return;
    const host = hostOf(steps, focus.seq);
    setOpen((o) => new Set(o).add(host));
    requestAnimationFrame(() => document.getElementById(`step-${host}`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
  }, [focus, steps]);
  const toggle = (seq: number) => setOpen((o) => {
    const n = new Set(o);
    if (n.has(seq)) n.delete(seq); else n.add(seq);
    return n;
  });
  const rows = steps.filter((s, i) => !(s.kind === "context" && hostIndex(steps, i) >= 0));
  return (
    <table className="tbl step-table">
      <colgroup><col className="c-n" /><col className="c-type" /><col /><col className="c-out" /><col className="c-time" /></colgroup>
      <thead><tr>
        <th>#</th><th>{t("investigation.col_type")}</th><th>{t("investigation.col_objective")}</th>
        <th>{t("investigation.col_outcome")}</th><th>{t("investigation.col_time")}</th>
      </tr></thead>
      <tbody>
        {rows.map((s) => {
          const mentis = steps.filter((m, i) => m.kind === "context" && steps[hostIndex(steps, i)]?.seq === s.seq);
          const isOpen = open.has(s.seq);
          const ids = [s.seq, ...mentis.map((m) => m.seq)];
          return (
            <Fragment key={s.seq}>
              <tr className={`step-row${isOpen ? " open" : ""}`} data-status={s.status} id={anchors ? `step-${s.seq}` : undefined}
                onClick={() => toggle(s.seq)} aria-expanded={isOpen}>
                <td className="mono muted">{s.seq}</td>
                <td><span className="step-type"><span className="chev"><Icon name="chevron" size={12} /></span>{typeLabel(s, source, t)}</span></td>
                <td className="step-goal">{objective(s, t)}</td>
                <td>{outcome(s, t, mentis.length)}{ids.some((n) => cited.has(n)) && (
                  <span className="muted">{hasOutcome(s) && " · "}{t("investigation.evidence_n", { n: cited.get(ids.find((n) => cited.has(n))!) })}</span>)}</td>
                <td className="mono muted">{formatTime(s.created_at)}</td>
              </tr>
              {isOpen && (
                <tr className="step-detail-row">
                  <td colSpan={5}>
                    <StepDetail run={run} step={s} inv={inv} source={source} canAct={canAct} mentis={mentis} />
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

/** The step a Mentis consultation of the screening belongs to: the query or lookup before it. */
function hostIndex(steps: InvestigationStep[], i: number): number {
  for (let j = i - 1; j >= 0; j--) if (steps[j].kind !== "context") return j;
  return -1;
}

function hostOf(steps: InvestigationStep[], seq: number): number {
  const i = steps.findIndex((s) => s.seq === seq);
  if (i < 0 || steps[i].kind !== "context") return seq;
  const h = hostIndex(steps, i);
  return h >= 0 ? steps[h].seq : seq;
}

type T = (key: string, opts?: Record<string, unknown>) => string;

function typeLabel(s: InvestigationStep, source: string, t: T): string {
  const d = s.data;
  if (s.kind === "query") return d.tables?.length ? t("investigation.type_query_table", { source, table: d.tables[0] }) : t("investigation.type_query", { source });
  if (s.kind === "lookup") return t("investigation.type_lookup", { product: d.product ?? d.integration ?? "", operation: d.operation ?? "" });
  if (s.kind === "context") return t("investigation.type_mentis");
  if (s.kind === "plan") return t("investigation.type_plan");
  if (s.kind === "related") return t("investigation.type_related");
  return t(`investigation.kind_${s.kind}`, { source, product: d.product ?? "" });
}

function objective(s: InvestigationStep, t: T): string {
  const d = s.data;
  if (s.kind === "context") return d.question ?? "";
  if (s.kind === "plan") return firstLine(d.text ?? "");
  if (s.kind === "related") return t("investigation.related", { count: d.count, value: d.value });
  return d.purpose ?? firstLine(d.query ?? "");
}

function outcome(s: InvestigationStep, t: T, mentis: number) {
  const d = s.data;
  const extra = mentis > 0 ? ` · ${t("investigation.with_mentis")}` : "";
  if (s.status === "held") return <span className="tag warn">{t("investigation.out_held")}</span>;
  if (s.status === "dismissed") return <span className="muted">{t("investigation.out_dismissed")}</span>;
  if (s.status === "failed" || s.status === "refused") return <span className="tag danger">{t("investigation.out_refused")}</span>;
  if (s.kind === "query") return <>{t("investigation.rows", { count: d.row_count ?? 0 })}{d.truncated ? ` · ${t("investigation.truncated")}` : ""}{extra}</>;
  if (s.kind === "lookup") return d.error ? <span className="tag danger">{t("investigation.out_refused")}</span>
    : <>{t("investigation.found", { count: d.records?.length ?? 0 })}{extra}</>;
  if (s.kind === "context") return <>{d.answer ? t("investigation.mentis_sources", { count: d.sources?.length ?? 0 }) : t("investigation.kv_no_answer")}</>;
  if (s.kind === "related") return <>{d.count}</>;
  return null;
}

function hasOutcome(s: InvestigationStep): boolean {
  return s.kind !== "plan";
}

function firstLine(text: string): string {
  const line = text.split("\n").map((l) => l.replace(/^[#>*\-\d.\s]+/, "").trim()).find(Boolean) ?? "";
  return line.length > 160 ? `${line.slice(0, 157)}…` : line;
}
