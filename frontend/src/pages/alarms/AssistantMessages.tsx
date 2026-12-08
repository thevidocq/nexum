import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { AiRun, AiRunResult } from "../../api/types";
import { copyText } from "../../components/clipboard";
import { useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { formatDateTime, formatDuration, formatTime } from "../../i18n";
import { percent } from "./useAlarmData";

export type Feedback = 1 | -1 | null;

/** One exchange of the assistant: the request (a question, or an analysis asked for or started by the pipeline)
 *  and the AI's reply. Actions sit under each message, as in Mentis: copy and edit under a question; feedback,
 *  copy and retry under a reply. */
export function Turn({ run, busy, onEdit, onRetry, onUse, feedback, onFeedback }: {
  run: AiRun; busy: boolean; onEdit?: (text: string) => void; onRetry?: () => void; onUse?: (r: AiRunResult) => void;
  feedback: Feedback; onFeedback?: (value: Feedback) => void;
}) {
  const { t } = useTranslation();
  const ask = run.kind === "question" ? run.question ?? ""
    : t(run.trigger === "automatic" ? "assistant.auto_analysis" : "assistant.analysis_request");
  return (
    <div className="turn">
      <UserMessage text={ask} at={run.created_at} who={run.trigger === "automatic" ? t("assistant.pipeline") : run.requested_label}
        onEdit={run.kind === "question" ? onEdit : undefined} busy={busy} />
      <AiMessage run={run} onRetry={onRetry} onUse={onUse} feedback={feedback} onFeedback={onFeedback} />
    </div>
  );
}

function UserMessage({ text, at, who, onEdit, busy }: {
  text: string; at: string; who: string; onEdit?: (text: string) => void; busy: boolean;
}) {
  const { t } = useTranslation();
  return (
    <div className="msg-user">
      <div className="bubble">{text}</div>
      <div className="msg-foot">
        <CopyAction text={text} label={t("assistant.copy_question")} />
        {onEdit && (
          <button type="button" className="icon-btn" aria-label={t("assistant.edit")} title={busy ? t("assistant.edit_busy") : t("assistant.edit")}
            disabled={busy} onClick={() => onEdit(text)}>
            <Icon name="pencil" size={15} />
          </button>
        )}
        <time className="msg-time" dateTime={at} title={`${who} · ${formatDateTime(at)}`}>{clock(at)}</time>
      </div>
    </div>
  );
}

function AiMessage({ run, onRetry, onUse, feedback, onFeedback }: {
  run: AiRun; onRetry?: () => void; onUse?: (r: AiRunResult) => void; feedback: Feedback; onFeedback?: (value: Feedback) => void;
}) {
  const { t } = useTranslation();
  const busy = run.status === "queued" || run.status === "running";
  const done = run.status === "succeeded" && run.result;
  const took = run.started_at && run.finished_at ? Date.parse(run.finished_at) - Date.parse(run.started_at) : null;
  return (
    <div className="answer-wrap">
      <div className="answer-card">
        {busy && <div className="msg-text muted with-spinner"><span className="spinner" aria-hidden="true" />{t(run.status === "queued" ? "ai.queued" : "ai.running")}</div>}
        {run.status === "failed" && (
          <div className="msg-text danger-text">{t(`errors.${run.error_code}`, { defaultValue: run.error_message ?? run.error_code ?? "" })}</div>
        )}
        {done && (run.kind === "question" ? <Answer r={run.result!} /> : <AnalysisReply r={run.result!} onUse={onUse} />)}
        {done && (
          <div className="answer-model" title={t(`ai.mode_${run.mode}`)}>
            {t(`ai.mode_short_${run.mode}`)}{run.model && ` · ${run.model}`}{took != null && ` · ${formatDuration(took)}`}
          </div>
        )}
      </div>
      {!busy && (
        <div className="msg-foot">
          {done && onFeedback && <>
            <button type="button" className={`icon-btn${feedback === 1 ? " on" : ""}`} aria-pressed={feedback === 1}
              aria-label={t("assistant.helpful")} title={t("assistant.helpful")} onClick={() => onFeedback(feedback === 1 ? null : 1)}>
              <Icon name="thumbUp" size={15} />
            </button>
            <button type="button" className={`icon-btn down${feedback === -1 ? " on" : ""}`} aria-pressed={feedback === -1}
              aria-label={t("assistant.not_helpful")} title={t("assistant.not_helpful")} onClick={() => onFeedback(feedback === -1 ? null : -1)}>
              <Icon name="thumbDown" size={15} />
            </button>
          </>}
          {done && <CopyAction text={plainText(run, t)} label={t("assistant.copy_answer")} />}
          {run.status === "failed" && onRetry && (
            <button type="button" className="icon-btn" aria-label={t("ai.retry")} title={t("ai.retry")} onClick={onRetry}>
              <Icon name="refresh" size={15} />
            </button>
          )}
          {run.finished_at && <time className="msg-time" dateTime={run.finished_at} title={formatDateTime(run.finished_at)}>{clock(run.finished_at)}</time>}
        </div>
      )}
    </div>
  );
}

function Answer({ r }: { r: AiRunResult }) {
  return (
    <>
      <div className="msg-text">{r.answer}</div>
      {!!r.sources?.length && <ul className="msg-sources">{r.sources.map((s, i) => <li key={i}>{s}</li>)}</ul>}
    </>
  );
}

function AnalysisReply({ r, onUse }: { r: AiRunResult; onUse?: (r: AiRunResult) => void }) {
  const { t } = useTranslation();
  return (
    <>
      {(r.proposed_outcome || r.confidence != null) && (
        <div className="msg-verdict">
          {r.proposed_outcome ? t(`outcome.${r.proposed_outcome}`) : "—"}
          {r.confidence != null && <span className="muted"> · {t("ai.confidence").toLowerCase()} {percent(r.confidence)}</span>}
        </div>
      )}
      {r.hypothesis && <div className="msg-text">{r.hypothesis}</div>}
      {!!r.evidence?.length && (
        <div className="msg-part"><div className="msg-label">{t("analysis.evidence")}</div>
          <ul>{r.evidence.map((e, i) => <li key={i}>{e.finding}</li>)}</ul></div>
      )}
      {r.recommendations && (
        <div className="msg-part"><div className="msg-label">{t("analysis.recommendations")}</div>
          <div className="msg-text">{r.recommendations}</div></div>
      )}
      {onUse && <button type="button" className="link-btn" onClick={() => onUse(r)}>{t("assistant.use")}</button>}
    </>
  );
}

/** Copy, with a check mark for a moment when done and an error message when the browser refuses. */
function CopyAction({ text, label }: { text: string; label: string }) {
  const { t } = useTranslation();
  const toast = useToast();
  const [done, setDone] = useState(false);
  const copy = () => void copyText(text).then((ok) => {
    if (!ok) { toast.failure(t("common.copy_failed")); return; }
    setDone(true);
    setTimeout(() => setDone(false), 1500);
  });
  return (
    <button type="button" className="icon-btn" aria-label={label} title={label} onClick={copy}>
      <Icon name={done ? "check" : "copy"} size={15} />
    </button>
  );
}

/** "17:43" today, the short date and time otherwise. */
function clock(iso: string): string {
  return new Date(iso).toDateString() === new Date().toDateString() ? formatTime(iso) : formatDateTime(iso);
}

/** A reply as plain text, for the clipboard. */
function plainText(run: AiRun, t: (key: string) => string): string {
  const r = run.result!;
  if (run.kind === "question") return [r.answer, ...(r.sources ?? [])].filter(Boolean).join("\n");
  return [
    r.proposed_outcome && t(`outcome.${r.proposed_outcome}`),
    r.hypothesis,
    r.evidence?.length ? `${t("analysis.evidence")}:\n${r.evidence.map((e) => `- ${e.finding}`).join("\n")}` : null,
    r.recommendations ? `${t("analysis.recommendations")}:\n${r.recommendations}` : null,
  ].filter(Boolean).join("\n\n");
}
