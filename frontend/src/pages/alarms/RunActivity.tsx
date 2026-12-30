import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation } from "../../api/types";

/** The investigation in progress: what it is doing now and for how long (a wait on Mentis can last minutes), with
 *  the action that stops it. */
export function RunActivity({ run, waiting, stopping, onStop }: { run: Investigation;
  /** For the investigations of the case's other alarms. */
  waiting?: boolean; stopping: boolean; onStop: () => void }) {
  const { t } = useTranslation();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  const a = run.activity;
  const label = waiting ? t("investigation.activity_case_analyses") : activityText(run, t);
  const since = a ? a.since * 1000 : run.started_at ? Date.parse(run.started_at) : Date.parse(run.created_at);
  return (
    <div className="run-activity">
      <span className="muted with-spinner"><span className="spinner" aria-hidden="true" />{label}</span>
      <span className="muted mono">{elapsed(now - since)}</span>
      <button className="btn small" type="button" disabled={stopping} onClick={onStop}>{t("investigation.stop")}</button>
    </div>
  );
}

/** What the run is doing now. */
export function activityText(run: Investigation, t: (key: string, opts?: Record<string, unknown>) => string): string {
  return run.status === "queued" ? (run.not_before && !run.queue ? t("investigation.activity_limit") : run.queue ? t("investigation.activity_queued_at", { ...run.queue }) : t("investigation.activity_queued"))
    : run.activity ? t(`investigation.activity_${run.activity.kind}`, { detail: run.activity.detail ?? "" }) : t("investigation.running");
}

function elapsed(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
