import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import type { AiRun, AiRunResult } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { formatDateTime } from "../../i18n";
import { percent, useAiRuns } from "./useAlarmData";

/** The AI assistant of one alarm, on the right of the page (over it on phones): the alarm's analyses and the
 *  analysts' questions as one conversation, oldest first. Automatic analyses arrive here and in the journal. */
export function AssistantPanel({ alarmId, reference, canAsk, onClose, onUse }: {
  alarmId: string; reference: string; canAsk: boolean; onClose: () => void; onUse: (r: AiRunResult) => void;
}) {
  const { t } = useTranslation();
  const ai = useAiRuns(alarmId);
  const thread = [...(ai.runs.data ?? [])].reverse();
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [thread.length, ai.busy]);
  useEffect(() => {
    document.documentElement.classList.add("assistant-open");
    const esc = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape" && !document.querySelector(".modal-backdrop")) onClose();
    };
    window.addEventListener("keydown", esc);
    return () => { document.documentElement.classList.remove("assistant-open"); window.removeEventListener("keydown", esc); };
  }, [onClose]);

  return (
    <aside className="assistant" aria-label={t("assistant.title")}>
      <header className="assistant-head">
        <div className="assistant-title">
          <Icon name="spark" size={16} />
          <h2>{t("assistant.title")}</h2>
          {reference && <span className="muted mono">{reference}</span>}
        </div>
        <button type="button" className="icon-btn" onClick={onClose} aria-label={t("common.close")} title={t("common.close")}>
          <Icon name="x" />
        </button>
      </header>
      <div className="assistant-body">
        <ErrorAlert error={ai.runs.error} />
        {ai.runs.data && thread.length === 0 && (
          <div className="assistant-empty">
            <p className="muted">{t("assistant.empty")}</p>
            {canAsk && (
              <button type="button" className="btn" disabled={ai.start.isPending} onClick={() => ai.start.mutate(undefined)}>
                {t("assistant.analyse")}
              </button>
            )}
          </div>
        )}
        {thread.map((run) => <Turn key={run.id} run={run} onUse={canAsk ? onUse : undefined} />)}
        <div ref={end} />
      </div>
      {canAsk && (
        <footer className="assistant-foot">
          <ErrorAlert error={ai.start.error} />
          <Composer busy={ai.busy || ai.start.isPending} onSend={(q) => ai.start.mutate(q)} />
          <p className="muted small">{t("assistant.disclaimer")}</p>
        </footer>
      )}
    </aside>
  );
}

function Turn({ run, onUse }: { run: AiRun; onUse?: (r: AiRunResult) => void }) {
  const { t } = useTranslation();
  const ask = run.kind === "question" ? run.question : t(run.trigger === "automatic" ? "assistant.auto_analysis" : "assistant.analysis_request");
  const busy = run.status === "queued" || run.status === "running";
  return (
    <div className="turn">
      <div className="msg msg-user">
        <div className="msg-meta">{run.trigger === "automatic" ? t("assistant.pipeline") : run.requested_label} · {formatDateTime(run.created_at)}</div>
        <div className="msg-text">{ask}</div>
      </div>
      <div className="msg msg-ai">
        <div className="msg-meta">{t("assistant.ai")} · {t(`ai.mode_${run.mode}`)}{run.finished_at && ` · ${formatDateTime(run.finished_at)}`}</div>
        {busy && <div className="msg-text muted with-spinner"><span className="spinner" aria-hidden="true" />{t(run.status === "queued" ? "ai.queued" : "ai.running")}</div>}
        {run.status === "failed" && (
          <div className="msg-text danger-text">{t(`errors.${run.error_code}`, { defaultValue: run.error_message ?? run.error_code ?? "" })}</div>
        )}
        {run.status === "succeeded" && run.result && (run.kind === "question"
          ? <Answer r={run.result} />
          : <AnalysisReply r={run.result} onUse={onUse} />)}
      </div>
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

/** The question box: Enter sends, Shift+Enter starts a new line. */
function Composer({ busy, onSend }: { busy: boolean; onSend: (q: string) => void }) {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const send = (e?: FormEvent) => {
    e?.preventDefault();
    const q = text.trim();
    if (!q || busy) return;
    onSend(q);
    setText("");
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => { if (e.key === "Enter" && !e.shiftKey) send(e); };
  return (
    <form className="composer" onSubmit={send}>
      <label className="visually-hidden" htmlFor="assistant-question">{t("assistant.placeholder")}</label>
      <textarea id="assistant-question" className="input" rows={2} maxLength={4000} value={text}
        placeholder={t("assistant.placeholder")} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} />
      <button className="btn primary" type="submit" disabled={busy || !text.trim()}>{t("assistant.send")}</button>
    </form>
  );
}
