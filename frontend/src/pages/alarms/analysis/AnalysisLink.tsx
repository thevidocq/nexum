import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

/** Opens the investigation from the inside: live while it runs, whole once it is over. `fromTab`: the link is in the
 *  Investigation tab, which the browser's Back must find open again (the tab is not in the address by itself). */
export function AnalysisLink({ alarmId, runId, caseId, fromTab }: { alarmId: string; runId: string; caseId?: string; fromTab?: boolean }) {
  const { t } = useTranslation();
  return <Link className="analysis-link" to={`/alarms/${alarmId}/analysis?run=${runId}${caseId ? `&case=${caseId}` : ""}`}
    onClick={() => { if (fromTab) window.history.replaceState(window.history.state, "", "?tab=investigation"); }}>{t("analysis.show")}</Link>;
}
