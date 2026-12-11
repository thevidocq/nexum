import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { JournalEntry } from "../../api/types";
import { newKey } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";

/** What analysts write (only notes now; actions and communications from before read as notes). */
const WRITTEN: JournalEntry["type"][] = ["note", "action", "organization_communication"];

/** Unsent text is kept per alarm in the browser, so a reload or an expired session does not lose it. */
function useDraft(alarmId: string): [string, (v: string) => void] {
  const key = `nexum.draft.${alarmId}`;
  const [value, setValue] = useState(() => {
    try {
      return localStorage.getItem(key) ?? "";
    } catch {
      return "";
    }
  });
  const set = (v: string) => {
    setValue(v);
    try {
      if (v) localStorage.setItem(key, v);
      else localStorage.removeItem(key);
    } catch {
      /* storage unavailable */
    }
  };
  return [value, set];
}

function SystemText({ e }: { e: JournalEntry }) {
  const { t } = useTranslation();
  const d = e.details ?? {};
  const ev = d.event as string | undefined;
  const st = (s: unknown) => (s ? t(`state.${String(s)}`) : "—");
  switch (ev) {
    case "imported": return <>{t("journal.ev_imported", { connector: d.connector, ref: d.ref ?? "" })}</>;
    case "source_status": return <>{t("journal.ev_source_status", { connector: d.connector, from: d.from ?? "—", to: d.to ?? "—" })}</>;
    case "taken": return <>{t("journal.ev_taken", { from: st(d.from_state), to: st(d.to_state) })}</>;
    case "released": return <>{t("journal.ev_released")}</>;
    case "assigned": return <>{t("journal.ev_assigned", { assignee: d.assignee })}</>;
    case "state_changed": return <>{t("journal.ev_state_changed", { from: st(d.from), to: st(d.to) })}</>;
    case "closed": return <>{t("journal.ev_closed", { outcome: t(`outcome.${String(d.outcome)}`) })}</>;
    case "reopened": return <>{t("journal.ev_reopened")}</>;
    case "ai_analysis": return <>{t("journal.ev_ai_analysis", {
      outcome: d.outcome ? t(`outcome.${String(d.outcome)}`) : "—",
      confidence: d.confidence == null ? "—" : `${Math.round(Number(d.confidence) * 100)}%`,
      mode: t(`ai.mode_${String(d.mode)}`) })}</>;
    case "ai_investigation": return <>{t("journal.ev_ai_investigation", {
      outcome: d.outcome ? t(`outcome.${String(d.outcome)}`) : "—",
      confidence: d.confidence == null ? "—" : `${Math.round(Number(d.confidence) * 100)}%` })}</>;
    case "ai_analysis_failed": return <>{t("journal.ev_ai_analysis_failed", {
      reason: t(`errors.${String(d.error_code)}`, { defaultValue: String(d.error_code) }) })}</>;
    case "case_joined": return <>{t("journal.ev_case_joined", { case: d.case, reason: t(`cases.reason_${String(d.reason)}`) })}
      {d.shared ? <> · <span className="mono">{String(d.shared)}</span></> : null}</>;
    case "case_left": return <>{t("journal.ev_case_left", { case: d.case })}</>;
    case "case_verdict": return <>{t("journal.ev_case_verdict", { from: d.from })}</>;
    case "playbook_started": return <>{t("journal.ev_playbook_started", { playbook: d.playbook, product: d.product })}
      {typeof d.run_url === "string" && d.run_url.startsWith("https://") && <>{" · "}<a href={d.run_url} target="_blank" rel="noreferrer">{String(d.run_id || d.run_url)}</a></>}</>;
    case "playbook_failed": return <>{t("journal.ev_playbook_failed", { playbook: d.playbook, product: d.product })}</>;
    default: return null;
  }
}

/** Where an entry sits on the activity timeline: its dot says what kind of event it is. */
function kindOf(e: JournalEntry): string {
  if (e.type === "mentis") return e.details?.event === "ai_analysis_failed" ? "failed" : "ai";
  if (e.type === "ingestion" || e.type === "sync" || e.type === "enrichment") return "source";
  if (e.type === "state_change" && e.details?.event === "closed") return "closed";
  if (e.details?.event === "playbook_failed") return "failed";
  return "change";
}

/** The alarm's timeline: what happened, newest first, in one list (import, source status, owner and state changes,
 *  AI investigations, the notes of the analysts), and a note to add (`prefill`: a reply of the assistant). Entries written before as actions or
 *  communications to the organization show as notes. */
export function JournalTab({ alarmId, canWrite, prefill }: { alarmId: string; canWrite: boolean;
  prefill?: { text: string; at: number } | null }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [body, setBody] = useDraft(alarmId);
  const keyRef = useRef(newKey());
  useEffect(() => { keyRef.current = newKey(); }, [alarmId]);
  // A reply of the assistant: added after what is already written; nothing is saved until *Add note*.
  useEffect(() => { if (prefill) setBody(body.trim() ? `${body.trim()}\n\n${prefill.text}` : prefill.text); },
    [prefill?.at]); // eslint-disable-line react-hooks/exhaustive-deps
  const q = useQuery({ queryKey: ["journal", alarmId], queryFn: () => api.get<JournalEntry[]>(`/api/v1/alarms/${alarmId}/journal`) });

  const add = useMutation({
    // The same key until the entry is stored: a resend after a network error cannot create it twice.
    mutationFn: () => api.create<JournalEntry>(`/api/v1/alarms/${alarmId}/journal`,
      { type: "note", body, organization_visible: false }, keyRef.current),
    onSuccess: () => {
      setBody("");
      keyRef.current = newKey();
      void qc.invalidateQueries({ queryKey: ["journal", alarmId] });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (body.trim()) add.mutate();
  };

  return (
    <div className="doc doc-follow">
      {canWrite && (
        <form onSubmit={submit} className="note-composer">
          <label className="note-field">
            <span className="visually-hidden">{t("journal.text")}</span>
            <textarea className="input" rows={2} maxLength={20000} value={body} onChange={(e) => setBody(e.target.value)}
              placeholder={t("journal.placeholder")} />
          </label>
          <button className="btn primary" type="submit" disabled={add.isPending || !body.trim()}>{t("journal.add")}</button>
        </form>
      )}
      <ErrorAlert error={add.error ?? q.error} />
      {q.data && q.data.length === 0 && <div className="empty">{t("journal.empty")}</div>}
      <ol className="journal timeline">
        {q.data?.map((e) => {
          const system = !WRITTEN.includes(e.type);
          const sysText = system ? <SystemText e={e} /> : null;
          const hasNote = (e.type === "state_change" && (e.details?.note || e.details?.event === "closed" || e.details?.event === "reopened"))
            || e.details?.event === "ai_analysis";
          return (
            <li key={e.id} className={system ? "system" : ""} data-kind={kindOf(e)}>
              <div className="entry">
                <div className="meta">
                  <span className="who">{e.author_label.startsWith("connector:") ? e.author_label.slice(10) : e.author_label}</span>
                  <time dateTime={e.created_at}>{formatDateTime(e.created_at)}</time>
                </div>
                {sysText && <div className="body">{sysText}</div>}
                {(!system || hasNote) && <div className="body">{e.body}</div>}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
