import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation, InvestigationStep } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Markdown } from "../../components/Markdown";
import { formatDateTime, formatTime } from "../../i18n";
import { RecordList } from "../integrations/RecordList";
import { RunActivity } from "./RunActivity";
import type { InvestigationApi } from "./useInvestigation";

/** Every step of the alarm's investigations, oldest first, on one timeline: the analyst's requests, the agent's
 *  plans, queries (with the held ones to run or dismiss), context, related alarms and verdicts. */
export function InvestigationTrace({ runs, inv, source, canAct }: {
  runs: Investigation[]; // oldest first
  inv: InvestigationApi;
  source: string;
  canAct: boolean;
}) {
  const { t } = useTranslation();
  const latest = runs[runs.length - 1];
  const steps = runs.flatMap((r) => r.steps.map((s) => ({ run: r, step: s })));
  const queries = steps.filter((x) => x.step.kind === "query" && x.step.status === "ok").length;
  const context = steps.filter((x) => x.step.kind === "context" || (x.step.kind === "triage" && x.step.data.context)).length;
  const busy = latest && (latest.status === "queued" || latest.status === "running");
  const cited = new Map<string, number>();
  for (const r of runs) for (const e of r.result?.verdict.evidence ?? []) for (const s of e.steps) cited.set(`${r.id}:${s}`, e.n);

  return (
    <section className="panel">
      <div className="panel-head">{t("investigation.trace_title")}
        <span className="ph-right muted">{t("investigation.trace_counts", { queries, context })}</span></div>
      <ol className="journal timeline trace">
        {steps.map(({ run, step }, i) => (
          <Fragment key={`${run.id}:${step.seq}`}>
            {runs.length > 1 && step.seq === 1 && (
              <li className="run-sep"><span>{t(run.question ? "investigation.run_follow_up" : run.trigger === "automatic" ? "investigation.run_automatic" : "investigation.run_started",
                { who: run.requested_label, when: formatDateTime(run.created_at) })}</span></li>
            )}
            {(step.seq === 1 || phaseOf(step) !== phaseOf(steps[i - 1].step)) && (
              <li className="run-sep phase"><span>{t(`investigation.phase_${phaseOf(step)}`)}</span></li>
            )}
            <Step run={run} step={step} inv={inv} source={source} canAct={canAct && run.id === latest.id}
              evidence={cited.get(`${run.id}:${step.seq}`)} latest={run.id === latest.id} />
          </Fragment>
        ))}
        {busy && (
          <li data-kind="running"><div className="entry">
            <RunActivity run={latest} stopping={inv.stop.isPending} onStop={() => inv.stop.mutate(latest)} />
            <ErrorAlert error={inv.stop.error} />
          </div></li>
        )}
        {latest?.status === "failed" && (
          <li data-kind="failed"><div className="entry">
            <div className="meta"><span className="who">{latest.error_code === "stopped" ? latest.error_message : t("investigation.agent")}</span>
              <span>{t(latest.error_code === "stopped" ? "investigation.stopped" : "investigation.failed")}</span>
              {latest.finished_at && <time>{formatTime(latest.finished_at)}</time>}</div>
            {latest.error_code !== "stopped" && (
              <div className="body">{t(`errors.${latest.error_code}`, { defaultValue: latest.error_message ?? latest.error_code ?? "" })}</div>)}
            <ErrorAlert error={inv.start.error} />
            <div className="actions">
              <button className="btn small" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(undefined)}>
                {t("investigation.start_again")}</button>
            </div>
          </div></li>
        )}
      </ol>
    </section>
  );
}

type Phase = "request" | "classification" | "screening" | "enrichment" | "verdict";

/** The stage of the investigation a step belongs to (recorded on the step by the agent). */
function phaseOf(step: InvestigationStep): Phase {
  if (step.kind === "request") return "request";
  if (step.data.stage) return step.data.stage as Phase;
  return step.kind === "triage" ? "classification" : step.kind === "verdict" ? "verdict" : "screening";
}

function Step({ run, step, inv, source, canAct, evidence, latest }: {
  run: Investigation; step: InvestigationStep; inv: InvestigationApi; source: string; canAct: boolean;
  evidence?: number; latest: boolean;
}) {
  const { t } = useTranslation();
  const d = step.data;
  const who = step.kind === "request" ? d.by : t("investigation.agent");
  const kindLabel = step.kind === "triage" ? t("investigation.kind_triage") : step.kind === "query"
    ? t(step.status === "held" ? "investigation.kind_query_held" : "investigation.kind_query", { source })
    : t(`investigation.kind_${step.kind}`, { product: d.product ?? "" });
  const dataKind = step.kind === "verdict" ? "closed" : step.kind === "triage" ? "change" : step.status === "held" ? "held"
    : step.status === "failed" || step.status === "refused" ? "failed" : step.kind === "request" ? "change" : "ai";
  return (
    <li id={latest ? `step-${step.seq}` : undefined} data-kind={dataKind}>
      <div className={`entry${step.status === "held" ? " held" : ""}`}>
        <div className="meta">
          <span className="who">{who}</span>
          <span>{kindLabel}{evidence !== undefined && <> · {t("investigation.evidence_n", { n: evidence })}</>}</span>
          <time>{formatTime(step.created_at)}</time>
        </div>
        {step.kind === "request" && <div className="body">{d.text}</div>}
        {step.kind === "plan" && <div className="body"><Markdown text={d.text ?? ""} /></div>}
        {step.kind === "triage" && (
          <div className="body">
            <div className="triage-head">
              <strong>{t(`category.${d.category}`)}</strong>
              {d.severity && <><span className="sep">·</span>{t("investigation.triage_severity", { severity: t(`severity.${d.severity}`) })}</>}
            </div>
            {d.hypothesis && <p className="triage-text">{d.hypothesis}</p>}
            {d.rationale && <p className="hint">{d.rationale}</p>}
            {d.questions?.length > 0 && (
              <>
                <div className="hint">{t("investigation.triage_questions")}</div>
                <ul className="triage-questions">{d.questions.map((q: string, i: number) => <li key={i}>{q}</li>)}</ul>
              </>
            )}
            {!d.classified && <div className="hint">{t("investigation.triage_default")}</div>}
            {d.context && (
              <details className="triage-context">
                <summary>{d.context.answer ? t("investigation.triage_context", { n: d.context.sources?.length ?? 0 })
                  : t("investigation.triage_context_failed", { reason: t(`errors.${d.context.error_code}`, { defaultValue: d.context.error_code ?? "" }) })}</summary>
                {d.context.answer && <Markdown text={d.context.answer} />}
                {d.context.question && <div className="hint">{t("investigation.asked", { q: d.context.question })}</div>}
                {d.context.sources?.length > 0 && <div className="hint">{t("investigation.sources", { list: d.context.sources.join(" · ") })}</div>}
              </details>
            )}
          </div>
        )}
        {step.kind === "query" && <QueryStep run={run} step={step} inv={inv} source={source} canAct={canAct} />}
        {step.kind === "context" && (
          <div className="body">{d.answer ? <Markdown text={d.answer} /> : t(`errors.${d.error_code}`, { defaultValue: d.error_code ?? "" })}
            {d.question && <div className="hint">{t("investigation.asked", { q: d.question })}</div>}
            {d.sources?.length > 0 && <div className="hint">{t("investigation.sources", { list: d.sources.join(" · ") })}</div>}
          </div>
        )}
        {step.kind === "lookup" && (
          <div className="body">
            {d.purpose && <div>{d.purpose}</div>}
            <div className="hint">{t("investigation.lookup_args", { args: Object.entries(d.args ?? {}).map(([k, v]) => `${k} ${v}`).join(" · ") || d.operation })}
              {" · "}{d.integration}</div>
            {d.error ? <span className="tag danger">{d.error}</span>
              : <><div className="hint">{t("investigation.lookup_line", { operation: d.operation, count: d.records?.length ?? 0 })}</div>
                <RecordList records={d.records ?? []} /></>}
          </div>
        )}
        {step.kind === "related" && (
          <div className="body">{t("investigation.related", { count: d.count, value: d.value })}
            {d.items?.length > 0 && <div className="hint">{d.items.map((x: { reference: string | null; title: string }) => x.reference ?? x.title).join(" · ")}</div>}
          </div>
        )}
        {step.kind === "verdict" && (
          <div className="body">{t("investigation.verdict_line", {
            outcome: d.outcome ? t(`outcome.${d.outcome}`) : t("investigation.undetermined"), n: Math.round(d.confidence * 100) })}</div>
        )}
      </div>
    </li>
  );
}

function QueryStep({ run, step, inv, source, canAct }: {
  run: Investigation; step: InvestigationStep; inv: InvestigationApi; source: string; canAct: boolean;
}) {
  const { t } = useTranslation();
  const d = step.data;
  const [edit, setEdit] = useState(false);
  const [text, setText] = useState<string>(d.query ?? "");
  const [rows, setRows] = useState(false);
  const pending = inv.runHeld.isPending || inv.dismissHeld.isPending;
  return (
    <>
      {d.purpose && <div className="body">{d.purpose}</div>}
      {step.status === "held" && (
        <div className="held-reason">{t("investigation.held_reason", { reason: t(`investigation.reason_${d.reason}`, { defaultValue: d.reason }) })}</div>
      )}
      {edit ? <textarea className="input mono query-edit" rows={Math.min(12, text.split("\n").length + 1)} value={text} onChange={(e) => setText(e.target.value)} />
        : <pre className="query">{d.query}</pre>}
      <div className="query-meta">
        {step.status === "ok" && <span>{t("investigation.rows", { count: d.row_count })}{d.truncated && <> · {t("investigation.truncated")}</>}</span>}
        {d.tables?.length > 0 && <span className="mono">{d.tables.join(", ")}</span>}
        {d.approved_by && <span>{t("investigation.run_by", { who: d.approved_by })}{d.edited && <> · {t("investigation.edited")}</>}</span>}
        {step.status === "dismissed" && <span>{t("investigation.dismissed_by", { who: d.dismissed_by })}</span>}
        {(step.status === "failed" || step.status === "refused") && (
          <span className="tag danger">{t(`investigation.reason_${d.reason}`, { defaultValue: d.message ?? d.reason })}</span>)}
        {step.status === "ok" && d.sample?.length > 0 && (
          <button type="button" className="link-btn" onClick={() => setRows((o) => !o)}>{t(rows ? "investigation.hide_rows" : "investigation.show_rows")}</button>
        )}
        {d.open_url && <a href={d.open_url} target="_blank" rel="noopener noreferrer">{t("investigation.open_in", { source })} <Icon name="external" size={12} /></a>}
      </div>
      {rows && (
        <div className="table-wrap sample">
          <table className="tbl">
            <thead><tr>{d.columns.map((c: string) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>{d.sample.map((r: unknown[], i: number) => (
              <tr key={i}>{r.map((c, j) => <td key={j} className="mono">{c === null ? "" : String(c)}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {step.status === "held" && canAct && (
        <>
          <ErrorAlert error={inv.runHeld.error ?? inv.dismissHeld.error} />
          <div className="actions">
            <button className="btn small" type="button" disabled={pending} onClick={() => inv.dismissHeld.mutate({ run, step })}>{t("investigation.dismiss")}</button>
            {!edit && <button className="btn small" type="button" onClick={() => setEdit(true)}>{t("investigation.edit")}</button>}
            <button className="btn small primary" type="button" disabled={pending || !text.trim()}
              onClick={() => inv.runHeld.mutate({ run, step, query: edit ? text : undefined }, { onSuccess: () => setEdit(false) })}>
              {t("investigation.run")}</button>
          </div>
        </>
      )}
    </>
  );
}
