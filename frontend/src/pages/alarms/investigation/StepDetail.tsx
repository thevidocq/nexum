import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Investigation, InvestigationStep } from "../../../api/types";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import { CitedText } from "../../../components/Citations";
import { Markdown } from "../../../components/Markdown";
import { RecordList } from "../../integrations/RecordList";
import type { InvestigationApi } from "../useInvestigation";
import { RelatedStep } from "./RelatedStep";
import type { ScreeningRow } from "./steps";

/** The full content of a screening step, opened under its row: why the agent took it, then the query with its rows
 *  and actions, what Mentis said, the records a lookup found, the related alarms. */
export function StepDetail({ run, row, evidence = [], inv, source, canAct }: {
  run: Investigation; row: ScreeningRow; evidence?: { n: number; finding: string }[]; inv: InvestigationApi; source: string; canAct: boolean;
}) {
  const { t } = useTranslation();
  const step = row.step;
  const d = step.data;
  return (
    <div className="step-detail">
      {evidence.length > 0 && (
        <div className="step-evidence"><span className="step-label">{t("investigation.evidence_in_verdict")}</span>
          <ul>{evidence.map((e) => <li key={e.n}><span className="mono muted">E{e.n}</span> <CitedText text={e.finding} /></li>)}</ul></div>
      )}
      {row.reason && (
        <div className="step-reason"><span className="step-label">{t("investigation.reason")}</span><Markdown text={row.reason} /></div>
      )}
      {step.kind === "query" && <QueryStep run={run} step={step} inv={inv} source={source} canAct={canAct} />}
      {step.kind === "context" && (
        <>
          {d.question && <div className="step-reason"><span className="step-label">{t("investigation.mentis_question")}</span>{d.question}</div>}
          {step.status === "running" ? null
            : d.answer ? <Markdown text={d.answer} />
              : <MentisFailure code={d.error_code} detail={d.error_detail} />}
          {d.sources?.length > 0 && <div className="hint"><CitedText text={t("investigation.sources", { list: d.sources.join(" · ") })} /></div>}
        </>
      )}
      {step.kind === "lookup" && (
        <>
          <div className="hint">{t("investigation.lookup_args", { args: Object.entries(d.args ?? {}).map(([k, v]) => `${k} ${v}`).join(" · ") || d.operation })}
            {" · "}{d.integration}</div>
          {d.error ? <span className="tag danger">{d.error}</span> : <RecordList records={d.records ?? []} />}
        </>
      )}
      {step.kind === "related" && <RelatedStep value={d.value} days={d.days} items={d.items ?? []} />}
      {step.kind === "analysis" && <AnalysisStep d={d} />}
    </div>
  );
}

/** The investigation of another alarm of the case, in short; in full on that alarm's page. */
function AnalysisStep({ d }: { d: InvestigationStep["data"] }) {
  const { t } = useTranslation();
  const evidence: string[] = d.evidence ?? [];
  const like: { ref: string | null; title: string; not_the_same?: string }[] = d.with ?? [];
  return (
    <>
      <div className="step-reason"><Markdown text={d.summary ?? ""} /></div>
      {evidence.length > 0 && <div className="step-evidence"><span className="step-label">{t("investigation.analysis_evidence")}</span>
        <ul>{evidence.map((e, i) => <li key={i}><Markdown text={e} /></li>)}</ul></div>}
      {like.length > 0 && <div className="step-evidence"><span className="step-label">{t("investigation.analysis_with")}</span>
        <ul>{like.map((a, i) => <li key={i}><span className="mono">{a.ref}</span> {a.title}{a.not_the_same && <> · {a.not_the_same}</>}</li>)}</ul></div>}
      <Link to={`/alarms/${d.alarm_id}`}>{t("investigation.analysis_open")}</Link>
    </>
  );
}

export function QueryStep({ run, step, inv, source, canAct }: {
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

/** Why Mentis gave no answer: the code's text and, when Mentis said it, its reason. */
export function MentisFailure({ code, detail, plain }: { code?: string | null; detail?: string | null; plain?: boolean }) {
  const { t } = useTranslation();
  const text = t(`errors.${code}`, { defaultValue: code ?? "" });
  return <span className={plain ? undefined : "warn-text"}>{text}{detail && detail !== text ? <span className="muted"> ({detail})</span> : null}</span>;
}

