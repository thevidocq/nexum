import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import type { AiRunResult } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Turn } from "./AssistantMessages";
import { useAiRuns } from "./useAlarmData";

/** The AI assistant of one alarm, on the right of the page (over it on phones): the alarm's analyses and the
 *  analysts' questions as one conversation, oldest first. Automatic analyses arrive here and in the journal. */
export function AssistantPanel({ alarmId, reference, canAsk, onClose, onUse }: {
  alarmId: string; reference: string; canAsk: boolean; onClose: () => void; onUse: (r: AiRunResult) => void;
}) {
  const { t } = useTranslation();
  const ai = useAiRuns(alarmId);
  const thread = [...(ai.runs.data ?? [])].reverse();
  const end = useRef<HTMLDivElement>(null);
  const [question, setQuestion] = useState("");
  const busy = ai.busy || ai.start.isPending;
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
        {thread.map((run) => (
          <Turn key={run.id} run={run} busy={busy} onUse={canAsk ? onUse : undefined}
            onEdit={canAsk ? (text) => { setQuestion(text); document.getElementById("assistant-question")?.focus(); } : undefined}
            onRetry={canAsk && !busy ? () => ai.start.mutate(run.kind === "question" ? run.question ?? undefined : undefined) : undefined}
            feedback={run.feedback ?? null} onFeedback={(value) => ai.feedback.mutate({ id: run.id, value })} />
        ))}
        <div ref={end} />
      </div>
      {canAsk && (
        <footer className="assistant-foot">
          <ErrorAlert error={ai.start.error ?? ai.feedback.error} />
          <Composer text={question} setText={setQuestion} busy={busy} onSend={(q) => ai.start.mutate(q)} />
          <p className="muted small">{t("assistant.disclaimer")}</p>
        </footer>
      )}
    </aside>
  );
}

/** The question box: Enter sends, Shift+Enter starts a new line. */
function Composer({ text, setText, busy, onSend }: { text: string; setText: (v: string) => void; busy: boolean; onSend: (q: string) => void }) {
  const { t } = useTranslation();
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
