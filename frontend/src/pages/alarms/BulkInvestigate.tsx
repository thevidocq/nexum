import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { ErrorAlert } from "../../components/Feedback";

interface BulkResult { started: number; skipped: Record<string, string> }

/** The queue's selection: start the agent's investigation on every selected alarm at once (up to 100). Alarms that
 *  cannot start (an AI run already going on) are skipped and counted. */
export function BulkInvestigate({ selected, onDone, onClear }: {
  selected: string[]; onDone: () => void; onClear: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const start = useMutation({
    mutationFn: () => api.post<BulkResult>("/api/v1/investigations/bulk", { alarm_ids: selected }),
    onSuccess: () => {
      for (const key of ["alarms", "alarm-counts", "alarm-severity-counts"]) void qc.invalidateQueries({ queryKey: [key] });
      onDone();
    },
  });
  const r = start.data;
  const busy = r ? Object.values(r.skipped).filter((c) => c === "ai_analysis_running").length : 0;
  if (selected.length === 0 && !r && !start.error) return null;
  return (
    <div className="bulk-bar">
      {selected.length > 0 && <>
        <span>{t("alarms.selected", { count: selected.length })}</span>
        <button className="btn small primary" type="button" disabled={start.isPending || selected.length > 100}
          onClick={() => { start.reset(); start.mutate(); }}>{t("alarms.bulk_investigate")}</button>
        <button className="btn small" type="button" onClick={onClear}>{t("alarms.clear_selection")}</button>
        {selected.length > 100 && <span className="muted">{t("alarms.bulk_max")}</span>}
      </>}
      {r && (
        <span className="muted">{t("alarms.bulk_result", { count: r.started })}
          {busy > 0 && <> · {t("alarms.bulk_busy", { count: busy })}</>}
          {Object.keys(r.skipped).length - busy > 0 && <> · {t("alarms.bulk_skipped", { count: Object.keys(r.skipped).length - busy })}</>}
        </span>
      )}
      <ErrorAlert error={start.error} />
    </div>
  );
}
