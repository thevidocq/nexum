import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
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
  const sends = run.source_update_policy !== "never" && !!run.source_accepts_updates;
  const note = !run.source_accepts_updates ? "investigation.note_no_updates"
    : run.source_update_policy === "never" ? "investigation.note_manual" : "investigation.approve_note";
  const pct = Math.round(v.confidence * 100);
  const submitEdit = () => inv.approve.mutate({ run, comment, tags: tags.split(",").map((x) => x.trim()).filter(Boolean) },
    { onSuccess: () => setMode("view") });

  return (
    <section className="panel verdict-card">
      <div className="panel-head">
        {t("investigation.verdict_title")}
        <span className={`review-badge ${run.review_state ?? ""}`}>{t(`investigation.review_${run.review_state}`)}</span>
        <SendState run={run} source={source} />
      </div>
      <div className="verdict-body">
        <div className="verdict-main">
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
          {v.evidence.length > 0 && (
            <ol className="evidence">
              {v.evidence.map((e) => (
                <li key={e.n}>
                  {e.steps.length > 0
                    ? <button type="button" className="link-btn" onClick={() => onStep(e.steps[0])}>{t("investigation.evidence_n", { n: e.n })}</button>
                    : <span className="muted">{t("investigation.evidence_n", { n: e.n })}</span>}
                  <span className="sep">·</span>{e.finding}
                </li>
              ))}
            </ol>
          )}
          {(v.questions?.length ?? 0) > 0 && (
            <div className="verdict-questions">
              <div className="label">{t("investigation.questions_title", { done: answered(v), total: v.questions!.length })}</div>
              <ul>
                {v.questions!.map((q, i) => (
                  <li key={i}>
                    <span className={`q-state ${q.status}`}>{t(`investigation.q_${q.status}`)}</span>
                    <span>{q.question}{q.answer && <span className="muted"> — {q.answer}</span>}
                      {q.steps.length > 0 && <> <button type="button" className="link-btn" onClick={() => onStep(q.steps[0])}>{t("investigation.step_n", { n: q.steps[0] })}</button></>}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {v.recommendations && <p className="muted recommend">{v.recommendations}</p>}
        </div>
        <div className="verdict-update">
          <div className="label">{t(run.review_state === "approved" ? "investigation.approved_comment" : "investigation.proposed_comment", { source })}</div>
          {mode === "edit"
            ? <textarea className="input" rows={7} value={comment} onChange={(e) => setComment(e.target.value)} />
            : <div className="comment-box">{update.comment}</div>}
          <div className="label">{t("investigation.tags")}</div>
          {mode === "edit"
            ? <input className="input mono" value={tags} onChange={(e) => setTags(e.target.value)} placeholder={t("investigation.tags_hint")} />
            : <div className="mono">{update.tags.length ? update.tags.join(" · ") : "—"}</div>}
          <div className="label">{t("investigation.excluded")}</div>
          <div>{t("investigation.closure_excluded")}</div>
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
              onClick={() => inv.approve.mutate({ run })}>{sends ? t("investigation.approve_send", { source }) : t("investigation.approve")}</button>
          </div>
        )}
        {open && canDecide && mode === "edit" && (
          <div className="actions">
            <button className="btn" type="button" onClick={() => setMode("view")}>{t("common.cancel")}</button>
            <button className="btn primary" type="button" disabled={inv.approve.isPending || !comment.trim()} onClick={submitEdit}>
              {sends ? t("investigation.approve_edited_send", { source }) : t("investigation.approve_edited")}</button>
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

/** Questions of the classification the investigation answered (confirmed or refuted). */
export function answered(v: { questions?: { status: string }[] }): number {
  return (v.questions ?? []).filter((q) => q.status === "confirmed" || q.status === "refuted").length;
}
