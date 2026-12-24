import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Outcome } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { OUTCOMES } from "./AlarmBits";
import { ErrorAlert } from "./Feedback";
import { Modal } from "./Modal";

interface BulkResult { done: number; skipped: Record<string, string> }
interface Assignee { id: string; display_name: string }

type Kind = "alarms" | "cases";

/** The selection bar of the alarm queue and of the case list: run the investigation (a case's: its lead alarm's), assign,
 *  or close everything selected at once (up to 100; a case's: its open alarms). Each action reports how many it changed
 *  and how many it skipped. `toVerify`: the alarms of the selected cases that nobody has confirmed yet. */
export function BulkActions({ kind, selected, organizationId, toVerify = 0, onClear }: {
  kind: Kind; selected: string[]; organizationId: string | null; toVerify?: number; onClear: () => void;
}) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const qc = useQueryClient();
  const [dialog, setDialogState] = useState<null | "assign" | "close">(null);
  const n = selected.length;
  const tooMany = n > 100;

  const refresh = () => { for (const k of ["alarms", "alarm-counts", "alarm-severity-counts", "alarm-trend", "cases", "case-counts", "case-trend", "case"]) void qc.invalidateQueries({ queryKey: [k] }); };
  const act = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post<BulkResult>(`/api/v1/${kind}/bulk`, { [kind === "cases" ? "case_ids" : "alarm_ids"]: selected, ...body }),
    onSuccess: () => { refresh(); setDialogState(null); onClear(); },
  });

  // Opening or closing a dialog clears what the last action said: its error belongs to the dialog it was shown in.
  const setDialog = (d: typeof dialog) => { act.reset(); setDialogState(d); };

  if (n === 0 && !act.data && !act.error) return null;
  return (
    <div className="bulk-bar">
      {n > 0 && <>
        <span className="bulk-count">{t("alarms.selected", { count: n })}</span>
        {can("ai.use") && <button className="btn small primary" type="button" disabled={act.isPending || tooMany}
          onClick={() => act.mutate({ action: "investigate" })}>{t("alarms.bulk_investigate")}</button>}
        {can("alarm.handle") && <button className="btn small" type="button" disabled={tooMany}
          onClick={() => setDialog("assign")}>{t("alarms.bulk_assign")}</button>}
        {can("alarm.handle") && <button className="btn small" type="button" disabled={tooMany}
          onClick={() => setDialog("close")}>{t("alarms.bulk_close")}</button>}
        <button className="btn small ghost" type="button" onClick={onClear}>{t("alarms.clear_selection")}</button>
        {tooMany && <span className="muted">{t("alarms.bulk_max")}</span>}
      </>}
      {act.data && <span className="muted bulk-result">{t("alarms.bulk_done", { count: act.data.done })}
        {Object.keys(act.data.skipped).length > 0 && <> · {t("alarms.bulk_skipped", { count: Object.keys(act.data.skipped).length })}</>}</span>}
      <ErrorAlert error={act.error} />

      {dialog === "assign" && <AssignDialog kind={kind} n={n} organizationId={organizationId} pending={act.isPending} error={act.error}
        onClose={() => setDialog(null)} onSubmit={(user_id) => act.mutate({ action: "assign", user_id })} />}
      {dialog === "close" && <CloseManyDialog kind={kind} toVerify={toVerify} n={n} pending={act.isPending} error={act.error}
        onClose={() => setDialog(null)} onSubmit={(outcome, note) => act.mutate({ action: "close", outcome, note })} />}
    </div>
  );
}

/** Assign everything selected to one analyst (or take them all yourself). */
function AssignDialog({ kind, n, organizationId, pending, error, onClose, onSubmit }: {
  kind: Kind; n: number; organizationId: string | null; pending: boolean; error: unknown;
  onClose: () => void; onSubmit: (userId: string) => void;
}) {
  const { t } = useTranslation();
  const { me, can } = useAuth();
  const [userId, setUserId] = useState("");
  // Who can be assigned: only when the selection is within one organization and the user may assign to anyone.
  const people = useQuery({
    queryKey: ["assignable", organizationId], enabled: can("alarm.assign_any") && !!organizationId,
    queryFn: () => api.get<Assignee[]>(`/api/v1/alarms/assignable?organization_id=${organizationId}`),
  });
  return (
    <Modal title={t(`${kind}.bulk_assign_title`, { count: n })} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="button" disabled={pending || !userId}
        onClick={() => onSubmit(userId)}>{t("alarms.bulk_assign_confirm")}</button>
    </>}>
      <ErrorAlert error={error ?? people.error} />
      {kind === "cases" && <p className="dialog-lead">{t("cases.bulk_assign_lead")}</p>}
      <label className="field"><span>{t("alarm.owner")}</span>
        <select className="input" value={userId} onChange={(e) => setUserId(e.target.value)}>
          <option value="" disabled>{t("alarms.choose_owner")}</option>
          {me && <option value={me.id}>{t("alarms.assign_me")}</option>}
          {can("alarm.assign_any") && !organizationId && <option value="" disabled>{t("alarms.assign_one_org")}</option>}
          {people.data?.filter((p) => p.id !== me?.id).map((p) => <option key={p.id} value={p.id}>{p.display_name}</option>)}
        </select>
      </label>
    </Modal>
  );
}

/** Close everything selected with one outcome and note. "Duplicate" is excluded: it needs one original per alarm. */
function CloseManyDialog({ kind, toVerify, n, pending, error, onClose, onSubmit }: {
  kind: Kind; toVerify: number; n: number; pending: boolean; error: unknown; onClose: () => void; onSubmit: (o: Outcome, note: string) => void;
}) {
  const { t } = useTranslation();
  const [outcome, setOutcome] = useState<Outcome | "">("");
  const [note, setNote] = useState("");
  const ready = outcome && note.trim();
  return (
    <Modal title={t(`${kind}.bulk_close_title`, { count: n })} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="button" disabled={pending || !ready}
        onClick={() => ready && onSubmit(outcome as Outcome, note.trim())}>{t(`${kind}.bulk_close_confirm`, { count: n })}</button>
    </>}>
      <ErrorAlert error={error} />
      <p className="dialog-lead">{t(`${kind}.bulk_close_lead`, { count: n })}
        {toVerify > 0 && <> {t("cases.bulk_close_to_verify", { count: toVerify })}</>}</p>
      <label className="field"><span>{t("alarm.outcome")}</span>
        <select className="input" value={outcome} onChange={(e) => setOutcome(e.target.value as Outcome)}>
          <option value="" disabled>{t("alarm.choose_outcome")}</option>
          {OUTCOMES.filter((o) => o !== "duplicate").map((o) => <option key={o} value={o}>{t(`outcome.${o}`)}</option>)}
        </select>
        {outcome && <span className="hint">{t(`outcome.${outcome}_hint`)}</span>}
      </label>
      <label className="field"><span>{t("alarm.closing_note")}</span>
        <textarea className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)}
          placeholder={t("alarms.bulk_close_note_ph")} /></label>
    </Modal>
  );
}
