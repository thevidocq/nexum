import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { Investigation, JournalEntry } from "../../api/types";
import { newKey } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime, formatMinutes } from "../../i18n";
import { runTimes } from "./investigation/steps";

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
      outcome: d.outcome ? t(`outcome.${String(d.outcome)}`) : t("investigation.undetermined"),
      confidence: d.confidence == null ? "—" : `${Math.round(Number(d.confidence) * 100)}%`,
      mode: t(`ai.mode_${String(d.mode)}`) })}</>;
    case "ai_investigation": return <>{t("journal.ev_ai_investigation", {
      outcome: d.outcome ? t(`outcome.${String(d.outcome)}`) : t("investigation.undetermined"),
      confidence: d.confidence == null ? "—" : `${Math.round(Number(d.confidence) * 100)}%` })}</>;
    case "ai_analysis_failed": return <>{t("journal.ev_ai_analysis_failed", {
      reason: t(`errors.${String(d.error_code)}`, { defaultValue: String(d.error_code) }) })}</>;
    case "case_joined": return <>{t("journal.ev_case_joined", { case: d.case, reason: t(`cases.reason_${String(d.reason)}`) })}
      {d.shared ? <> · <span className="mono">{String(d.shared)}</span></> : null}</>;
    case "case_verdict_moved": return <>{t("journal.ev_case_verdict_moved", { case: d.case })}</>;
    case "case_follows": return <>{t("journal.ev_case_follows", { case: d.case })}</>;
    case "case_left": return <>{t("journal.ev_case_left", { case: d.case })}</>;
    case "case_verdict": return <>{t("journal.ev_case_verdict", { from: d.from })}</>;
    case "playbook_started": return <>{t("journal.ev_playbook_started", { playbook: d.playbook, product: d.product })}
      {typeof d.run_url === "string" && d.run_url.startsWith("https://") && <>{" · "}<a href={d.run_url} target="_blank" rel="noreferrer">{String(d.run_id || d.run_url)}</a></>}</>;
    case "playbook_failed": return <>{t("journal.ev_playbook_failed", { playbook: d.playbook, product: d.product })}</>;
    case "playbook_unknown": return <>{t("journal.ev_playbook_unknown", { playbook: d.playbook, product: d.product })}</>;
    case "verdict_approved": return <>{t(d.automatic ? "journal.ev_verdict_approved_auto" : "journal.ev_verdict_approved",
      { outcome: d.outcome ? t(`outcome.${String(d.outcome)}`) : t("investigation.undetermined") })}
      {d.edited ? ` · ${t("journal.comment_edited")}` : ""}{d.sent_to_source === false ? ` · ${t("journal.not_sent")}` : ""}</>;
    case "verdict_rejected": return <>{t("journal.ev_verdict_rejected", { outcome: d.outcome ? t(`outcome.${String(d.outcome)}`) : t("investigation.undetermined") })}</>;
    case "investigation_requested": return <>{t(d.after_rejection ? "journal.ev_investigation_after_rejection"
      : d.automatic ? (e.body ? "journal.ev_follow_up_auto" : "journal.ev_investigation_auto")
        : e.body ? "journal.ev_follow_up" : "journal.ev_investigation_requested")}</>;
    case "investigation_stopped": return <>{t("journal.ev_investigation_stopped")}</>;
    case "query_approved": return <>{t("journal.ev_query_approved", { step: d.step })}</>;
    case "query_dismissed": return <>{t("journal.ev_query_dismissed", { step: d.step })}</>;
    case "sync_resent": return <>{t(d.kind === "playbook_run" ? "journal.ev_playbook_resent" : "journal.ev_update_resent")}</>;
    case "source_closure_withdrawn": return <>{t("journal.ev_closure_withdrawn")}</>;
    case "source_update_sent": return <>{t("journal.ev_update_sent", { connector: d.connector ?? t("journal.the_source") })}
      {Array.isArray(d.parts) && d.parts.length > 0 ? `: ${d.parts.map((p) => t(`journal.part_${p}`)).join(", ")}` : ""}</>;
    case "source_update_failed": return <>{t("journal.ev_update_failed", { connector: d.connector ?? t("journal.the_source"),
      reason: t(`errors.${String(d.error_code)}`, { defaultValue: String(d.error_code) }) })}</>;
    case "duplicate_detected": return <>{t("journal.ev_duplicate", { of: d.of })}</>;
    case "rule_severity": return <>{t("journal.ev_rule_severity", { rule: d.rule, from: t(`severity.${String(d.from)}`), to: t(`severity.${String(d.to)}`) })}</>;
    case "separated": return <>{t("journal.ev_separated")}</>;
    case "owner_from_case": return <>{t("journal.ev_owner_from_case", { case: d.case })}</>;
    case "stalled_released": return <>{t("journal.ev_stalled", { hours: d.idle_hours })}</>;
    default: return <>{e.body}</>; // an event this page does not know: as written, never an empty row
  }
}

/** Events whose text (the reason, the request, the query's purpose) is shown under them. */
const WITH_TEXT = new Set(["ai_analysis", "verdict_rejected", "investigation_requested", "query_approved", "query_dismissed"]);

/** One action on several alarms of a case (taken, closed, joined together) is one entry, with their numbers. */
export function together(entries: JournalEntry[]): { entry: JournalEntry; refs: string[] }[] {
  const out = new Map<string, { entry: JournalEntry; refs: string[] }>();
  for (const e of entries) {
    const key = e.alarm_id ? JSON.stringify([e.created_at, e.type, e.author_label, e.body, e.details]) : e.id;
    const known = out.get(key);
    if (known) known.refs.push(e.alarm_ref ?? "—");
    else out.set(key, { entry: e, refs: e.alarm_id ? [e.alarm_ref ?? "—"] : [] });
  }
  return [...out.values()].map((x) => ({ ...x, refs: x.refs.sort((a, b) => a.length - b.length || a.localeCompare(b)) }));
}

/** Where an entry sits on the activity timeline: its dot says what kind of event it is. */
function kindOf(e: JournalEntry): string {
  const ev = e.details?.event;
  if (ev === "ai_analysis_failed" || ev === "source_update_failed" || ev === "playbook_failed" || ev === "playbook_unknown") return "failed";
  if (ev === "verdict_approved") return "closed";
  if (e.type === "mentis") return ev === "ai_investigation" || ev === "ai_analysis" ? "ai" : "change";
  if (e.type === "ingestion" || e.type === "sync" || e.type === "enrichment") return "source";
  if (e.type === "state_change" && e.details?.event === "closed") return "closed";
  if (e.details?.event === "playbook_failed") return "failed";
  return "change";
}

/** The alarm's timeline: what happened, newest first, in one list (import, source status, owner and state changes,
 *  AI investigations, the notes of the analysts), and a note to add. Entries written before as actions or
 *  communications to the organization show as notes. `caseId`: the timeline of that case, of all its alarms, each entry
 *  with their numbers; a note is written on its main alarm, `alarmId`. `runs`: its investigations, for how long each
 *  verdict took. */
export function JournalTab({ alarmId, caseId, runs, canWrite }: { alarmId: string; caseId?: string; runs?: Investigation[]; canWrite: boolean }) {
  const { t } = useTranslation();
  const times = useMemo(() => runTimes(runs ?? []), [runs]);
  const qc = useQueryClient();
  const [body, setBody] = useDraft(alarmId);
  // One key per text: resending the same text reuses it (never stored twice); an edited text is a new entry.
  const keyRef = useRef({ key: newKey(), body: "" });
  useEffect(() => { keyRef.current = { key: newKey(), body: "" }; }, [alarmId]);
  const q = useQuery({ queryKey: ["journal", alarmId, caseId ?? null],
    queryFn: () => api.get<JournalEntry[]>(caseId ? `/api/v1/cases/${caseId}/journal` : `/api/v1/alarms/${alarmId}/journal`), refetchInterval: 30_000 });
  const entries = together(q.data ?? []);

  const add = useMutation({
    // The same key until the entry is stored: a resend after a network error cannot create it twice.
    mutationFn: () => {
      if (keyRef.current.body !== body) keyRef.current = { key: newKey(), body };
      return api.create<JournalEntry>(`/api/v1/alarms/${alarmId}/journal`,
        { type: "note", body, organization_visible: false }, keyRef.current.key);
    },
    onSuccess: () => {
      setBody("");
      keyRef.current = { key: newKey(), body: "" };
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
            <span className="sr-only">{t("journal.text")}</span>
            <textarea className="input" rows={2} maxLength={20000} value={body} onChange={(e) => setBody(e.target.value)}
              placeholder={t("journal.placeholder")} />
          </label>
          <button className="btn primary" type="submit" disabled={add.isPending || !body.trim()}>{t("journal.add")}</button>
        </form>
      )}
      <ErrorAlert error={add.error ?? q.error} />
      {q.data && q.data.length === 0 && <div className="empty">{t("journal.empty")}</div>}
      <ol className="journal timeline">
        {entries.map(({ entry: e, refs }) => {
          const system = !WRITTEN.includes(e.type);
          const sysText = system ? <SystemText e={e} /> : null;
          const took = e.details?.event === "ai_investigation" ? times.get(String(e.details.run_id)) : undefined;
          const hasNote = (e.type === "state_change" && (e.details?.note || e.details?.event === "closed" || e.details?.event === "reopened"))
            || (WITH_TEXT.has(String(e.details?.event)) && !!e.body);
          return (
            <li key={e.id} className={system ? "system" : ""} data-kind={kindOf(e)}>
              <div className="entry">
                <div className="meta">
                  <span className="who">{e.author_label.startsWith("connector:") ? e.author_label.slice(10) : e.author_label}</span>
                  <time dateTime={e.created_at}>{formatDateTime(e.created_at)}</time>
                  {refs.length > 0 && <span className="mono muted">{refs.join(", ")}</span>}
                </div>
                {sysText && <div className="body">{sysText}{took !== undefined && <span className="muted"> · {formatMinutes(took)}</span>}</div>}
                {(!system || hasNote) && <div className="body">{e.body}</div>}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
