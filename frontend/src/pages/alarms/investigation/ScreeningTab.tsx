import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation } from "../../../api/types";
import { formatDateTime } from "../../../i18n";
import { RunActivity } from "../RunActivity";
import type { InvestigationApi } from "../useInvestigation";
import { FollowUp } from "./FollowUp";
import { StepTable } from "./StepTable";
import { isBusy, screeningRows } from "./steps";

/** Screening: what the agent did to verify the alarm, one run at a time (the latest by default, the earlier ones
 *  from the selector), with the analyst's request when the run is a follow-up. */
export function ScreeningTab({ runs, inv, source, canAct, focus }: {
  runs: Investigation[]; // newest first
  inv: InvestigationApi; source: string; canAct: boolean; focus?: { seq: number; at: number };
}) {
  const { t } = useTranslation();
  const latest = runs[0];
  const [selected, setSelected] = useState<string | undefined>(latest?.id);
  // A new run (a follow-up just requested) is shown as soon as it exists; a link from the verdict shows the latest.
  useEffect(() => setSelected(latest?.id), [latest?.id, focus]);
  const run = runs.find((r) => r.id === selected) ?? latest;
  if (!run) return <section className="panel"><div className="empty">{t("investigation.none")}</div></section>;
  const n = runs.length - runs.indexOf(run);
  const rows = screeningRows(run);
  const request = run.steps.find((s) => s.kind === "request");
  return (
    <div className="investigation">
      <section className="panel">
        <div className="panel-head">{t("investigation.screening_title")}
          <span className="ph-right">
            {runs.length > 1 ? (
              <select className="input run-select" value={run.id} onChange={(e) => setSelected(e.target.value)}
                aria-label={t("investigation.run_select")}>
                {runs.map((r, i) => (
                  <option key={r.id} value={r.id}>{runLabel(t, r, runs.length - i, runs.length)}</option>
                ))}
              </select>
            ) : <span className="muted">{runLabel(t, run, n, runs.length)}</span>}
          </span>
        </div>
        {request && (
          <div className="screening-request"><span className="muted">{t("investigation.request_by", { who: request.data.by })}</span> {request.data.text}</div>
        )}
        <StepTable key={run.id} run={run} rows={rows} inv={inv} source={source} canAct={canAct && run.id === latest.id}
          focus={run.id === latest.id ? focus : undefined} />
        {isBusy(run) && (
          <div className="screening-status">
            <RunActivity run={run} stopping={inv.stop.isPending} onStop={() => inv.stop.mutate(run)} />
          </div>
        )}
      </section>
      <FollowUp inv={inv} busy={isBusy(latest)} />
    </div>
  );
}

type T = (key: string, opts?: Record<string, unknown>) => string;

function runLabel(t: T, run: Investigation, n: number, total: number): string {
  const kind = run.question ? t("investigation.run_kind_follow_up") : t("investigation.run_kind_first");
  return t("investigation.run_label", { n, total, kind, when: formatDateTime(run.created_at) });
}
