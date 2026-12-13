import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation, Verdict } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { ModelLine } from "./investigation/ModelLine";
import { CheckAckDialog, CheckNotice } from "./investigation/VerdictCheck";
import { ContextNotice } from "./investigation/ContextNotice";
import { Icon } from "../../components/Icon";
import { Markdown } from "../../components/Markdown";
import { Modal } from "../../components/Modal";
import { formatDateTime } from "../../i18n";
import type { InvestigationApi } from "./useInvestigation";

/** The verdict band under the alarm's title, on every tab: the latest investigation's proposed verdict and the
 *  analyst's decision on it (approve as proposed or edited, reject with a reason). *Details* opens, inside the band
 *  and top to bottom, the answers to the questions, the evidence, the recommended actions and the update for the
 *  source. Closing the incident stays a separate action of the analyst. `scope`: the case's name and alarm count on
 *  a case page. `extra`: shown at the bottom of the details (the playbooks). */
export function VerdictCard({ run, inv, source, canDecide, onStep, scope, notice, extra, changed }: {
  run: Investigation;
  inv: InvestigationApi;
  source: string;
  canDecide: boolean;
  onStep: (seq: number) => void;
  scope?: string;
  /** A note beside the state (the occurrences of the series that came after the verdict). */
  notice?: string;
  extra?: ReactNode;
  /** The verdict changed after the analyst's request or rejection: what it was before. */
  changed?: string;
}) {
  const { t } = useTranslation();
  const v = run.result?.verdict;
  const [mode, setMode] = useState<"view" | "edit">("view");
  const [comment, setComment] = useState(v?.source_update.comment ?? "");
  const [full, setFull] = useState(false);
  // A long comment shows its first lines, faded, until *Show all*; a short one shows whole, with no link.
  const box = useRef<HTMLDivElement>(null);
  const [long, setLong] = useState(false);
  useLayoutEffect(() => { if (box.current && !full) setLong(box.current.scrollHeight > box.current.clientHeight + 1); });
  const [rejecting, setRejecting] = useState(false);
  const [acking, setAcking] = useState<{ comment?: string } | null>(null);
  const [details, setDetails] = useState(false);
  if (!v) return null;

  const open = run.review_state === "awaiting" || run.review_state === "needs_analyst";
  const update = run.approved_update ?? v.source_update;
  const error = inv.approve.error ?? inv.reject.error ?? inv.resend.error;
  const note = !run.source_accepts_updates ? "investigation.note_no_updates"
    : run.source_update_policy === "never" ? "investigation.note_manual" : "investigation.approve_note";
  const pct = Math.round(v.confidence * 100);
  // Block mode: a flagged verdict is approved only once the analyst confirms the issues were reviewed.
  const needsAck = v.check?.status === "issues" && v.check.mode === "block";
  const doApprove = (c: string | undefined, acknowledge = false) => inv.approve.mutate({ run, comment: c, acknowledge },
    { onSuccess: () => { setMode("view"); setAcking(null); } });
  const approveOrAsk = (c?: string) => (needsAck ? setAcking({ comment: c }) : doApprove(c));
  const submitEdit = () => approveOrAsk(comment);

  const actions = recommendationList(v.recommendations);

  const expanded = details || mode !== "view";
  return (
    <>
    {acking && <CheckAckDialog count={v.check?.issues.length ?? 0} pending={inv.approve.isPending} error={inv.approve.error}
      onClose={() => setAcking(null)} onConfirm={() => doApprove(acking.comment, true)} />}
    {rejecting && <RejectDialog source={source} pending={inv.reject.isPending} error={inv.reject.error} onClose={() => setRejecting(false)}
      onSubmit={(reason, again) => inv.reject.mutate({ run, reason, again }, { onSuccess: () => setRejecting(false) })} />}
    <section className="vband verdict" aria-label={t("investigation.verdict_title")}>
      <div className="vband-top">
        <div className="vband-main">
          <div className="vband-label">
            {scope ? t("investigation.verdict_of_case", { scope }) : t("investigation.verdict_title")}
            <span className="sep">·</span>{t(`investigation.review_${run.review_state}`)}
          </div>
          <div className="vband-verdict">
            <span className={`vband-outcome ${v.outcome ?? "undetermined"}`}>{v.outcome ? t(`outcome.${v.outcome}`) : t("investigation.undetermined")}</span>
            <span className="confidence">
              <span className="bar"><span style={{ width: `${pct}%` }} /></span>
              {t("investigation.confidence", { n: pct })}
            </span>
            {(v.questions?.length ?? 0) > 0 && (
              <span className="muted">{t("investigation.questions_done", { done: answered(v), total: v.questions!.length })}</span>
            )}
          </div>
          {(v.category || v.severity) && (
            <div className="kv-pair vband-facts">
              {v.category && <div><span className="k">{t("investigation.kv_category")}</span><span className="v">
                {v.reclassification_reason && v.initial_category && v.initial_category !== v.category
                  ? `${t(`category.${v.initial_category}`)} → ${t(`category.${v.category}`)}` : t(`category.${v.category}`)}</span></div>}
              {v.severity && <div><span className="k">{t("investigation.kv_severity")}</span><span className="v">
                {v.severity.from === v.severity.to ? t(`severity.${v.severity.to}`)
                  : `${t(`severity.${v.severity.from}`)} → ${t(`severity.${v.severity.to}`)}`}
                <span className={`sev-change ${v.severity.change}`}> · {t(`investigation.severity_${v.severity.change}`)}</span></span></div>}
            </div>
          )}
          {changed && <div className="vband-changed">{changed}</div>}
          {notice && <div className="vband-notice">{notice}</div>}
          <ContextNotice result={run.result} />
          <p className="vband-summary">{v.summary}{" "}
            <button type="button" className="link-btn" aria-expanded={expanded} onClick={() => setDetails((d) => !d)}
              disabled={mode !== "view"}>{expanded ? t("investigation.hide_details") : t("investigation.show_details")}</button>
          </p>
          <ModelLine runs={[run]} />
          <CheckNotice check={v.check} />
          {mode === "view" && (
            <div className="vband-update">
              <div className="vband-update-title">{t(run.review_state === "approved" ? "investigation.approved_update_title" : "investigation.update_title", { source })}</div>
              {update.comment.trim() ? <>
                <div ref={box} className={`comment-box md${full ? "" : " clamp"}${long && !full ? " faded" : ""}`}><Markdown text={update.comment} /></div>
                {(long || full) && <button type="button" className="link-btn" onClick={() => setFull((f) => !f)}>{t(full ? "common.show_less" : "common.show_all")}</button>}
              </> : <span className="warn-text">{t("investigation.comment_missing")}</span>}
              <SendState run={run} source={source} />
            </div>
          )}
        </div>
        <div className="vband-actions">
          {open && canDecide && mode === "view" && <>
            <button className="btn" type="button" onClick={() => setRejecting(true)}>{t("investigation.reject")}</button>
            <button className="btn" type="button" onClick={() => setMode("edit")}>{t("investigation.edit")}</button>
            <button className="btn primary" type="button" disabled={inv.approve.isPending}
              onClick={() => (update.comment.trim() ? approveOrAsk() : setMode("edit"))}>{t("investigation.approve")}</button>
          </>}
          {run.source_update?.status === "dead" && canDecide && (
            <button className="btn" type="button" disabled={inv.resend.isPending}
              onClick={() => run.source_update && inv.resend.mutate(run.source_update)}>{t("investigation.send_again")}</button>
          )}
        </div>
      </div>
      <ErrorAlert error={error} />
      {expanded && (
        <div className="vband-details">
          {(v.reclassification_reason || v.severity?.reason) && (
            <div className="kv-rows verdict-why">
              {v.reclassification_reason && <div className="kv-row"><span className="k">{t("investigation.why_category")}</span><span className="v">{v.reclassification_reason}</span></div>}
              {v.severity?.reason && <div className="kv-row"><span className="k">{t("investigation.why_severity")}</span><span className="v">{v.severity.reason}</span></div>}
            </div>
          )}
          {v.analysis && (
            <details className="verdict-analysis">
              <summary>{t("investigation.detailed_analysis")}</summary>
              <Markdown text={v.analysis} />
            </details>
          )}
          {(v.questions?.length ?? 0) > 0 && (
            <Section title={t("investigation.questions_title")}
              count={t("investigation.questions_done", { done: answered(v), total: v.questions!.length })}>
              <div className="qa-check">
                {v.questions!.map((q, i) => (
                  <div key={i} className={`qa-row ${q.status}`}>
                    <span className="qa-icon"><Icon name={STATUS_ICON[q.status]} size={16} /></span>
                    <div className="qa-body">
                      <div className="qa-q"><span className="qa-id mono">Q{i + 1}</span>{q.source === "analyst" && <span className="qa-src">{t("investigation.q_by_analyst", { who: q.by ?? "" })}</span>}{q.question}</div>
                      <div className="qa-a"><span className="q-status">{t(`investigation.q_${q.status}`)}</span>{q.answer && <><span className="sep">·</span>{q.answer}</>}</div>
                    </div>
                    <span className="qa-step">{q.steps.length > 0
                      ? <button type="button" className="link-btn" onClick={() => onStep(q.steps[0])}>{t("investigation.step_n", { n: q.steps[0] })}</button>
                      : <span className="muted">—</span>}</span>
                  </div>
                ))}
              </div>
            </Section>
          )}
          {v.evidence.length > 0 && (
            <Section title={t("investigation.evidence_title")} count={String(v.evidence.length)}>
              <ol className="evidence">
                {v.evidence.map((e) => (
                  <li key={e.n}>{e.finding}
                    {e.steps.length > 0 && <><span className="sep">·</span>
                      <button type="button" className="link-btn" onClick={() => onStep(e.steps[0])}>{t("investigation.step_n", { n: e.steps[0] })}</button></>}
                  </li>
                ))}
              </ol>
            </Section>
          )}
          {actions.length > 0 && (
            <Section title={t("investigation.recommendations_title")} count={String(actions.length)}>
              <ol className="recommend">{actions.map((a, i) => <li key={i}>{a}</li>)}</ol>
            </Section>
          )}
          {(v.sources?.length ?? 0) > 0 && (
            <Section title={t("investigation.kv_sources")} count={String(v.sources!.length)}>
              <ul className="inv-sources">{v.sources!.map((s) => <li key={s}>{s}</li>)}</ul>
            </Section>
          )}
          {mode === "edit" && (
            <Section title={t(run.review_state === "approved" ? "investigation.approved_update_title" : "investigation.update_title", { source })}
              count={t("investigation.update_hint")} className="verdict-update">
              <label className="field"><span>{t("investigation.comment_label")}</span>
                <textarea className="input" rows={7} value={comment} onChange={(e) => setComment(e.target.value)} /></label>
            </Section>
          )}
          <div className="verdict-foot">
            {open ? <span className="muted">{t(note, { source })}</span>
              : <span className="muted">{t(run.review_state === "approved" ? "investigation.approved_by" : "investigation.rejected_by",
                  { who: run.approved_update?.automatic ? t("investigation.by_policy") : run.reviewed_label ?? "—", when: formatDateTime(run.reviewed_at) })}
                {run.review_state === "approved" && run.approved_update?.edited && <> · {t("investigation.edited")}</>}
                {run.review_reason && <> · {run.review_reason}</>}</span>}
            {open && canDecide && mode === "edit" && (
              <div className="actions">
                <button className="btn" type="button" onClick={() => setMode("view")}>{t("common.cancel")}</button>
                <button className="btn primary" type="button" disabled={inv.approve.isPending || !comment.trim()} onClick={submitEdit}>
                  {t("investigation.approve")}</button>
              </div>
            )}
          </div>
          {extra}
        </div>
      )}
    </section>
    </>
  );
}

/** Where the approved update stands at the source: not sent, sending, sent, or not sent (dead letter). */
function SendState({ run, source }: { run: Investigation; source: string }) {
  const { t } = useTranslation();
  const u = run.source_update;
  if (!u) return <span className="send-state muted">{t("investigation.nothing_sent", { source })}</span>;
  if (u.status === "sent") return <span className="send-state sent">{t("investigation.sent", { source, when: formatDateTime(u.sent_at) })}</span>;
  if (u.status === "dead") {
    return <span className="send-state dead">{t("investigation.not_sent", { source, code: t(`errors.${u.last_error_code}`, { defaultValue: u.last_error_code ?? "" }) })}</span>;
  }
  return <span className="send-state muted">{t(u.attempts > 0 ? "investigation.retrying" : "investigation.sending", { source, n: u.attempts })}</span>;
}

const STATUS_ICON = { confirmed: "check-circle", ruled_out: "minus-circle", inconclusive: "alert-circle", unverified: "alert-circle" } as const;

/** Questions of the classification the investigation answered (confirmed or ruled out). */
export function answered(v: { questions?: { status: string }[] }): number {
  return (v.questions ?? []).filter((q) => q.status === "confirmed" || q.status === "ruled_out").length;
}

/** A titled section of the verdict card. */
function Section({ title, count, className, children }: { title: string; count?: string; className?: string; children: ReactNode }) {
  return (
    <section className={`verdict-sec ${className ?? ""}`}>
      <div className="verdict-sec-head">{title}{count && <span className="count">{count}</span>}</div>
      <div className="verdict-sec-body">{children}</div>
    </section>
  );
}

/** Recommended actions as a list; verdicts stored before 0.5 hold them as one text. */
function recommendationList(value: Verdict["recommendations"]): string[] {
  return (Array.isArray(value) ? value : value ? [value] : []).filter((x) => x.trim());
}

/** Reject the verdict, with the reason. Nothing goes to the source. With *Start a new investigation* (on by default)
 *  the investigation continues with the reason, which the AI verifies. */
function RejectDialog({ source, pending, error, onSubmit, onClose }: {
  source: string; pending: boolean; error: unknown; onSubmit: (reason: string, again: boolean) => void; onClose: () => void;
}) {
  const { t } = useTranslation();
  const [reason, setReason] = useState("");
  const [again, setAgain] = useState(true);
  return (
    <Modal title={t("investigation.reject_title")} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="submit" form="reject-form" disabled={pending || !reason.trim()}>{t("investigation.confirm_reject")}</button>
    </>}>
      <form id="reject-form" onSubmit={(e) => { e.preventDefault(); onSubmit(reason.trim(), again); }} style={{ display: "contents" }}>
        <ErrorAlert error={error} />
        <p className="muted" style={{ margin: 0 }}>{t("investigation.reject_intro", { source })}</p>
        <label className="field">
          <span>{t("investigation.reject_reason")}</span>
          <textarea className="input" rows={4} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder={t("investigation.reject_placeholder")} />
        </label>
        <label className="check"><input type="checkbox" checked={again} onChange={(e) => setAgain(e.target.checked)} /> {t("investigation.reject_again")}</label>
      </form>
    </Modal>
  );
}
