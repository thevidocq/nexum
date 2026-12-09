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
  const error = inv.approve.error ?? inv.reject.error;
  const pct = Math.round(v.confidence * 100);
  const submitEdit = () => inv.approve.mutate({ run, comment, tags: tags.split(",").map((x) => x.trim()).filter(Boolean) },
    { onSuccess: () => setMode("view") });

  return (
    <section className="panel verdict-card">
      <div className="panel-head">
        {t("investigation.verdict_title")}
        <span className={`review-badge ${run.review_state ?? ""}`}>{t(`investigation.review_${run.review_state}`)}</span>
        <span className="ph-right muted">{t("investigation.nothing_sent", { source })}</span>
      </div>
      <div className="verdict-body">
        <div className="verdict-main">
          <h3>{v.outcome ? t(`outcome.${v.outcome}`) : t("investigation.undetermined")}</h3>
          <div className="confidence">
            <span className="bar"><span style={{ width: `${pct}%` }} /></span>
            {t("investigation.confidence", { n: pct })}
          </div>
          <p>{v.summary}</p>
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
        {open ? <span className="muted">{t("investigation.approve_note", { source })}</span>
          : <span className="muted">{t(run.review_state === "approved" ? "investigation.approved_by" : "investigation.rejected_by",
              { who: run.reviewed_label ?? "—", when: formatDateTime(run.reviewed_at) })}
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
              {t("investigation.approve_edited")}</button>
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
