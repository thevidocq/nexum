import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { Alarm, AlarmPage, Outcome } from "../../api/types";
import { OUTCOMES } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { Modal } from "../../components/Modal";

interface Common {
  pending: boolean;
  error: unknown;
  onClose: () => void;
}

export function NoteDialog({ title, required = false, pending, error, onSubmit, onClose }: Common & {
  title: string;
  required?: boolean;
  onSubmit: (note: string) => void;
}) {
  const { t } = useTranslation();
  const [note, setNote] = useState("");
  return (
    <Modal title={title} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="submit" form="note-form" disabled={pending || (required && !note.trim())}>{t("common.confirm")}</button>
    </>}>
      <form id="note-form" onSubmit={(e) => { e.preventDefault(); onSubmit(note.trim()); }} style={{ display: "contents" }}>
        <ErrorAlert error={error} />
        <label className="field">
          <span>{required ? t("alarm.note_required") : t("alarm.note_optional")}</span>
          <textarea className="input" rows={4} maxLength={20000} value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
      </form>
    </Modal>
  );
}

export function CloseDialog({ alarm, pending, error, onSubmit, onClose }: Common & {
  alarm: Alarm;
  onSubmit: (body: { version: number; outcome: Outcome; note: string; duplicate_of: string | null }) => void;
}) {
  const { t } = useTranslation();
  const [outcome, setOutcome] = useState<Outcome | "">("");
  const [note, setNote] = useState("");
  const [ref, setRef] = useState("");
  const [lookup, setLookup] = useState("");
  const dup = useQuery({
    queryKey: ["dup-lookup", alarm.organization.id, lookup],
    // In the alarm's organization only: each source counts its own incidents, so the same number exists in several.
    queryFn: () => api.get<AlarmPage>(`/api/v1/alarms?view=all&limit=50&organization_id=${alarm.organization.id}&q=${encodeURIComponent(lookup)}`),
    enabled: outcome === "duplicate" && lookup.length > 0,
  });
  // The match belongs to the reference looked up: once the field is edited it is no longer valid.
  const others = dup.data?.items.filter((x) => x.id !== alarm.id) ?? [];
  // The alarm with that reference; else what the search found (the series of an occurrence, a title, an entity).
  const match = ref.trim() === lookup ? others.find((x) => x.external_ref === lookup) ?? others[0] ?? null : null;
  const ready = outcome && note.trim() && (outcome !== "duplicate" || match);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) onSubmit({ version: alarm.version, outcome: outcome as Outcome, note: note.trim(), duplicate_of: outcome === "duplicate" ? match!.id : null });
  };

  return (
    <Modal title={t("alarm.close")} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="submit" form="close-form" disabled={pending || !ready}>{t("alarm.close_confirm")}</button>
    </>}>
      <form id="close-form" onSubmit={submit} style={{ display: "contents" }}>
        <ErrorAlert error={error} />
        <label className="field">
          <span>{t("alarm.outcome")}</span>
          <select className="input" required value={outcome} onChange={(e) => setOutcome(e.target.value as Outcome)}>
            <option value="" disabled>{t("alarm.choose_outcome")}</option>
            {OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcome.${o}`)}</option>)}
          </select>
          {outcome && <span className="hint">{t(`outcome.${outcome}_hint`)}</span>}
        </label>
        {outcome === "duplicate" && (
          <label className="field">
            <span>{t("alarm.duplicate_of")}</span>
            <div style={{ display: "flex", gap: 8 }}>
              <input className="input mono" value={ref} placeholder={t("alarm.duplicate_placeholder")}
                onChange={(e) => setRef(e.target.value)}
                // Enter looks the reference up (it never submits with the match of an earlier reference).
                onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); setLookup(ref.trim()); } }} />
              <button className="btn" type="button" onClick={() => setLookup(ref.trim())}>{t("alarm.find")}</button>
            </div>
            {lookup && dup.data && (match
              ? <span className="hint">{t("alarm.duplicate_found", { ref: match.external_ref ?? "", title: match.title })}</span>
              : <span className="hint" style={{ color: "var(--danger-text)" }}>{t("alarm.duplicate_not_found")}</span>)}
          </label>
        )}
        <label className="field">
          <span>{t("alarm.closing_note")}</span>
          <textarea className="input" rows={4} required maxLength={20000} value={note} onChange={(e) => setNote(e.target.value)} />
          <span className="hint">{t("alarm.closing_note_hint")}</span>
        </label>
      </form>
    </Modal>
  );
}

export function AssignDialog({ alarm, pending, error, onSubmit, onClose }: Common & {
  alarm: Alarm;
  onSubmit: (userId: string) => void;
}) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["assignees", alarm.id], queryFn: () => api.get<{ id: string; display_name: string; role: string }[]>(`/api/v1/alarms/${alarm.id}/assignees`) });
  const [user, setUser] = useState("");
  return (
    <Modal title={t("alarm.assign")} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="button" disabled={pending || !user} onClick={() => onSubmit(user)}>{t("alarm.assign")}</button>
    </>}>
      <ErrorAlert error={error ?? q.error} />
      <label className="field">
        <span>{t("alarm.assignee")}</span>
        <select className="input" value={user} onChange={(e) => setUser(e.target.value)}>
          <option value="" disabled>{t("alarm.choose_assignee")}</option>
          {q.data?.filter((u) => u.id !== alarm.owner?.id).map((u) => (
            <option key={u.id} value={u.id}>{u.display_name} · {t(`roles.${u.role}`)}</option>
          ))}
        </select>
        <span className="hint">{t("alarm.assignee_hint")}</span>
      </label>
    </Modal>
  );
}
