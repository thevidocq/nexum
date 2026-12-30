import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ErrorAlert } from "../../../components/Feedback";
import { formatDateTime } from "../../../i18n";
import { usePlaybooks, type PlaybookRun } from "./usePlaybooks";
import { useAuth } from "../../../auth/AuthContext";

/** Remediation through the organization's SOAR: pick a playbook, confirm, and follow its start. The start goes
 *  through the outbox and runs once; a failed one is started again only by the analyst. */
export function PlaybooksPanel({ alarmId, canRun }: { alarmId: string; canRun: boolean }) {
  const { t } = useTranslation();
  const pb = usePlaybooks(alarmId, canRun);
  // A failed start can be sent again after the alarm is closed (approve, close, then the SOAR refuses).
  const canResend = useAuth().can("playbook.run");
  const [choice, setChoice] = useState("");
  const [confirming, setConfirming] = useState(false);
  const sources = pb.sources.data ?? [];
  const runs = pb.runs.data ?? [];
  if (!canRun && runs.length === 0) return null;
  if (canRun && pb.sources.isSuccess && sources.length === 0 && runs.length === 0) return null;

  const options = sources.flatMap((s) => s.playbooks.map((p) => ({ key: `${s.integration_id}|${p.id}`, source: s, playbook: p })));
  const picked = options.find((o) => o.key === choice);
  const start = () => {
    if (!picked) return;
    pb.start.mutate({ integration_id: picked.source.integration_id, playbook_id: picked.playbook.id, playbook_name: picked.playbook.name },
      { onSuccess: () => { setConfirming(false); setChoice(""); } });
  };

  return (
    <section className="panel playbooks">
      <div className="panel-head">{t("playbooks.title")}
        <span className="ph-right muted">{t("playbooks.hint")}</span></div>
      {canRun && (
        <div className="playbook-start">
          {sources.filter((s) => s.error).map((s) => (
            <div key={s.integration_id} className="hint danger-text">{s.integration}: {s.error}</div>
          ))}
          {!confirming ? (
            <div className="playbook-row">
              <select className="input" value={choice} onChange={(e) => setChoice(e.target.value)} aria-label={t("playbooks.choose")}
                disabled={pb.sources.isLoading || options.length === 0}>
                <option value="">{pb.sources.isLoading ? t("common.loading") : t("playbooks.choose")}</option>
                {sources.filter((s) => s.playbooks.length).map((s) => (
                  <optgroup key={s.integration_id} label={`${s.product} · ${s.integration}`}>
                    {s.playbooks.map((p) => <option key={p.id} value={`${s.integration_id}|${p.id}`}>{p.name}</option>)}
                  </optgroup>
                ))}
              </select>
              <button className="btn" type="button" disabled={!picked} onClick={() => { pb.confirm(); setConfirming(true); }}>{t("playbooks.start")}</button>
            </div>
          ) : picked && (
            <div className="playbook-row confirm">
              <span>{t("playbooks.confirm", { playbook: picked.playbook.name, product: `${picked.source.product} · ${picked.source.integration}` })}</span>
              <button className="btn" type="button" onClick={() => setConfirming(false)}>{t("common.cancel")}</button>
              <button className="btn primary" type="button" disabled={pb.start.isPending} onClick={start}>{t("playbooks.start")}</button>
            </div>
          )}
          <ErrorAlert error={pb.start.error ?? pb.sources.error} />
        </div>
      )}
      {runs.length > 0 && (
        <table className="tbl playbook-runs">
          <thead><tr>
            <th>{t("playbooks.col_playbook")}</th><th>{t("playbooks.col_soar")}</th><th>{t("playbooks.col_state")}</th>
            <th>{t("playbooks.col_by")}</th><th>{t("playbooks.col_time")}</th>
          </tr></thead>
          <tbody>{runs.map((r) => <RunRow key={r.id} run={r} canResend={canResend} resending={pb.resend.isPending}
            onResend={() => pb.resend.mutate(r)} />)}</tbody>
        </table>
      )}
      <ErrorAlert error={pb.resend.error} />
    </section>
  );
}

function RunRow({ run, canResend, resending, onResend }: {
  run: PlaybookRun; canResend: boolean; resending: boolean; onResend: () => void;
}) {
  const { t } = useTranslation();
  const [confirming, setConfirming] = useState(false);
  const unknown = run.last_error_code === "unknown_outcome"; // it may have started: never one click away from a second start
  return (
    <tr>
      <td>{run.playbook}</td>
      <td className="muted">{run.product} · {run.integration}</td>
      <td>
        {run.status === "sent" ? (
          <>{t("playbooks.state_started")}{run.run_url && <>{" · "}<a href={run.run_url} target="_blank" rel="noreferrer">{run.run_id || t("playbooks.open")}</a></>}</>
        ) : run.status === "dead" ? (
          <span className="danger-text" title={run.last_error ?? ""}>{t(unknown ? "playbooks.state_unknown" : "playbooks.state_failed")}
            {canResend && !confirming && <>{" · "}<button type="button" className="link-btn" disabled={resending}
              onClick={unknown ? () => setConfirming(true) : onResend}>{t("playbooks.send_again")}</button></>}</span>
        ) : <span className="muted">{t("playbooks.state_pending")}</span>}
        {run.status === "dead" && confirming && (
          <div className="playbook-row confirm">
            <span>{t("playbooks.confirm_unknown", { playbook: run.playbook, product: `${run.product} · ${run.integration}` })}</span>
            <button className="btn" type="button" onClick={() => setConfirming(false)}>{t("common.cancel")}</button>
            <button className="btn primary" type="button" disabled={resending} onClick={() => { setConfirming(false); onResend(); }}>{t("playbooks.send_again")}</button>
          </div>
        )}
        {run.status === "dead" && run.last_error && <div className="hint">{run.last_error}</div>}
      </td>
      <td className="muted">{run.requested_by}</td>
      <td className="mono muted">{formatDateTime(run.sent_at ?? run.created_at)}</td>
    </tr>
  );
}
