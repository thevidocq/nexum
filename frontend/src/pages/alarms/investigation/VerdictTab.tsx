import { useTranslation } from "react-i18next";
import type { Investigation } from "../../../api/types";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import type { InvestigationApi } from "../useInvestigation";
import { VerdictCard } from "../VerdictCard";
import { FollowUp } from "./FollowUp";
import { PlaybooksPanel } from "./PlaybooksPanel";
import { FailedCard, RunCard } from "./RunCard";
import { isBusy } from "./steps";

/** Verdict: what to decide on. The latest investigation's proposed verdict (with its questions and the steps that
 *  answer them); while one goes on, what it is doing; after a failure, why and Start again; without any, the
 *  action that starts one. */
export function VerdictTab({ alarmId, canRunPlaybooks, runs, inv, source, canDecide, onStep, onOpenScreening }: {
  alarmId: string; canRunPlaybooks: boolean;
  runs: Investigation[]; // newest first
  inv: InvestigationApi; source: string; canDecide: boolean; onStep: (seq: number) => void; onOpenScreening: () => void;
}) {
  const { t } = useTranslation();
  const latest = runs[0];
  if (inv.list.isLoading) return <div className="muted">{t("common.loading")}</div>;
  if (!latest) {
    return (
      <section className="panel">
        <div className="empty">
          <p style={{ margin: "0 0 12px" }}>{t("investigation.none")}</p>
          <ErrorAlert error={inv.start.error} />
          {(
            <button className="btn primary" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(undefined)}>
              <Icon name="spark" /> {t("investigation.start")}</button>
          )}
        </div>
      </section>
    );
  }
  const previous = runs.slice(1).find((r) => r.result?.verdict);
  return (
    <div className="investigation">
      {isBusy(latest) && <RunCard run={latest} previous={previous} inv={inv} onOpenPrevious={onOpenScreening} />}
      {latest.status === "failed" && <FailedCard run={latest} inv={inv} />}
      {latest.status === "succeeded" && latest.result?.verdict && (
        <VerdictCard key={`${latest.id}:${latest.version}`} run={latest} inv={inv} source={source} canDecide={canDecide} onStep={onStep} />
      )}
      <PlaybooksPanel alarmId={alarmId} canRun={canRunPlaybooks} />
      <FollowUp inv={inv} busy={isBusy(latest)} />
    </div>
  );
}
