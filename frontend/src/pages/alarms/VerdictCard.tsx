import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { formatDateTime } from "../../i18n";
import type { InvestigationApi } from "./useInvestigation";

/** The proposed verdict of the latest investigation and the analyst's decision on it: approve (as proposed or
 *  edited) or reject with a reason. Closing the incident stays a separate action of the analyst. */
export function VerdictCard({ run, inv, source, canDecide, onStep }: {
  run: Investigation;
  inv: InvestigationApi;
  source: string;
  canDecide: boolean;
  onStep: (seq: number) => void;
}) {
  const { t } = useTranslation();
  const v = run.result?.verdict;
  const [mode, setMode] = useState<"view" | "edit" | "reject">("view");
  const [comment, setComment] = useState(v?.source_update.comment ?? "");
  const [tags, setTags] = useState((v?.source_update.tags ?? []).join(", "));
  const [reason, setReason] = useState("");
  if (!v) return null;

  const open = run.review_state === "awaiting" || run.review_state === "needs_analyst";
  const update = run.approved_update ?? v.source_update;
  const error = inv.approve.error ?? inv.reject.error ?? inv.resend.error;
  const note = !run.source_accepts_updates ? "investigation.note_no_updates"
    : run.source_update_policy === "never" ? "investigation.note_manual" : "investigation.approve_note";
  const pct = Math.round(v.confidence * 100);
  const submitEdit = () => inv.approve.mutate({ run, comment, tags: tags.split(",").map((x) => x.trim()).filter(Boolean) },
    { onSuccess: () => setMode("view") });

  return (
    <section className="panel verdict-card">
      <div className="panel-head">
        {t("investigation.verdict_title")}
        <span className={`review-state ${run.review_state ?? ""}`}>{t(`investigation.review_${run.review_state}`)}</span>
        <SendState run={run} source={source} />
      </div>
      <div className="verdict-body">
        <div className="verdict-sec verdict-main">
          <h3>{v.outcome ? t(`outcome.${v.outcome}`) : t("investigation.undetermined")}</h3>
          <div className="confidence">
            <span className="bar"><span style={{ width: `${pct}%` }} /></span>
            {t("investigation.confidence", { n: pct })}
          </div>
          {v.reclassification_reason && v.category && (
            <div className="reclassified">
              {t("investigation.reclassified", { from: t(`category.${v.initial_category}`), to: t(`category.${v.category}`) })}
              <span className="muted"> · {v.reclassification_reason}</span>
            </div>
          )}
          <p>{v.summary}</p>
          {v.analysis && (
            <details className="verdict-analysis">
              <summary>{t("investigation.detailed_analysis")}</summary>
              <div>{v.analysis}</div>
            </details>
          )}
        </div>
        {v.evidence.length > 0 && (
          <div className="verdict-sec">
              <div className="verdict-label">{t("investigation.evidence_title")}</div>
              <ol className="evidence">
                {v.evidence.map((e) => (
                  <li key={e.n}>{e.finding}
                    {e.steps.length > 0 && <><span className="sep">·</span>
                      <button type="button" className="link-btn" onClick={() => onStep(e.steps[0])}>{t("investigation.step_n", { n: e.steps[0] })}</button></>}
                  </li>
                ))}
              </ol>
          </div>
        )}
        {(v.questions?.length ?? 0) > 0 && (
            <div className="verdict-sec">
              <div className="verdict-label">{t("investigation.questions_title")} <span className="count">{t("investigation.questions_done", { done: answered(v), total: v.questions!.length })}</span></div>
              <div className="qa-check">
                {v.questions!.map((q, i) => (
                  <div key={i} className={`qa-row ${q.status}`}>
                    <span className="qa-icon"><Icon name={STATUS_ICON[q.status]} size={16} /></span>
                    <div className="qa-body">
                      <div className="qa-q">{q.source === "analyst" && <span className="qa-src">{t("investigation.q_by_analyst", { who: q.by ?? "" })}</span>}{q.question}</div>
                      <div className="qa-a"><span className="q-status">{t(`investigation.q_${q.status}`)}</span>{q.answer && <><span className="sep">·</span>{q.answer}</>}</div>
                    </div>
                    <span className="qa-step">{q.steps.length > 0
                      ? <button type="button" className="link-btn" onClick={() => onStep(q.steps[0])}>{t("investigation.step_n", { n: q.steps[0] })}</button>
                      : <span className="muted">—</span>}</span>
                  </div>
                ))}
              </div>
            </div>
        )}
        {v.recommendations && (
          <div className="verdict-sec">
              <div className="verdict-label">{t("investigation.recommendations_title")}</div>
              <p className="recommend">{v.recommendations}</p>
          </div>
        )}
        <div className="verdict-sec verdict-update">
          <div className="verdict-label">{t(run.review_state === "approved" ? "investigation.approved_comment" : "investigation.proposed_comment", { source })}</div>
          {mode === "edit"
            ? <textarea className="input" rows={7} value={comment} onChange={(e) => setComment(e.target.value)} />
            : <div className="comment-box">{update.comment}</div>}
          {mode === "edit"
            ? <label className="field"><span>{t("investigation.tags_label", { source })}</span>
                <input className="input mono" value={tags} onChange={(e) => setTags(e.target.value)} placeholder={t("investigation.tags_hint")} /></label>
            : update.tags.length > 0 && (
              <div className="update-tags"><span className="muted">{t("investigation.tags_label", { source })}</span>
                {update.tags.map((x) => <span key={x} className="tag-chip mono">{x}</span>)}</div>
            )}
        </div>
      </div>
      {mode === "reject" && (
        <div className="verdict-reject">
          <label className="field"><span>{t("investigation.reject_reason")}</span>
            <textarea className="input" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus /></label>
        </div>
      )}
      <ErrorAlert error={error} />
      <div className="verdict-foot">
        {open ? <span className="muted">{t(note, { source })}</span>
          : <span className="muted">{t(run.review_state === "approved" ? "investigation.approved_by" : "investigation.rejected_by",
              { who: run.approved_update?.automatic ? t("investigation.by_policy") : run.reviewed_label ?? "—", when: formatDateTime(run.reviewed_at) })}
            {run.review_state === "approved" && run.approved_update?.edited && <> · {t("investigation.edited")}</>}
            {run.review_reason && <> · {run.review_reason}</>}</span>}
        {open && canDecide && mode === "view" && (
          <div className="actions">
            <button className="btn" type="button" onClick={() => setMode("reject")}>{t("investigation.reject")}</button>
            <button className="btn" type="button" onClick={() => setMode("edit")}>{t("investigation.edit")}</button>
            <button className="btn primary" type="button" disabled={inv.approve.isPending}
              onClick={() => inv.approve.mutate({ run })}>{t("investigation.approve")}</button>
          </div>
        )}
        {open && canDecide && mode === "edit" && (
          <div className="actions">
            <button className="btn" type="button" onClick={() => setMode("view")}>{t("common.cancel")}</button>
            <button className="btn primary" type="button" disabled={inv.approve.isPending || !comment.trim()} onClick={submitEdit}>
              {t("investigation.approve")}</button>
          </div>
        )}
        {run.source_update?.status === "dead" && canDecide && (
          <div className="actions">
            <button className="btn" type="button" disabled={inv.resend.isPending}
              onClick={() => run.source_update && inv.resend.mutate(run.source_update)}>{t("investigation.send_again")}</button>
          </div>
        )}
        {open && canDecide && mode === "reject" && (
          <div className="actions">
            <button className="btn" type="button" onClick={() => setMode("view")}>{t("common.cancel")}</button>
            <button className="btn danger" type="button" disabled={inv.reject.isPending || !reason.trim()}
              onClick={() => inv.reject.mutate({ run, reason }, { onSuccess: () => setMode("view") })}>{t("investigation.confirm_reject")}</button>
          </div>
        )}
      </div>
    </section>
  );
}

/** Where the approved update stands at the source: not sent, sending, sent, or not sent (dead letter). */
function SendState({ run, source }: { run: Investigation; source: string }) {
  const { t } = useTranslation();
  const u = run.source_update;
  if (!u) return <span className="ph-right muted">{t("investigation.nothing_sent", { source })}</span>;
  if (u.status === "sent") return <span className="ph-right send-state sent">{t("investigation.sent", { source, when: formatDateTime(u.sent_at) })}</span>;
  if (u.status === "dead") {
    return <span className="ph-right send-state dead">{t("investigation.not_sent", { source, code: t(`errors.${u.last_error_code}`, { defaultValue: u.last_error_code ?? "" }) })}</span>;
  }
  return <span className="ph-right muted">{t(u.attempts > 0 ? "investigation.retrying" : "investigation.sending", { source, n: u.attempts })}</span>;
}

const STATUS_ICON = { confirmed: "check-circle", ruled_out: "minus-circle", inconclusive: "alert-circle", unverified: "alert-circle" } as const;

/** Questions of the classification the investigation answered (confirmed or ruled out). */
export function answered(v: { questions?: { status: string }[] }): number {
  return (v.questions ?? []).filter((q) => q.status === "confirmed" || q.status === "ruled_out").length;
}
