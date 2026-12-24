import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

/** Opens the investigation from the inside: live while it runs, as a replay once it is over. */
export function AnalysisLink({ alarmId, runId, caseId }: { alarmId: string; runId: string; caseId?: string }) {
  const { t } = useTranslation();
  return <Link className="analysis-link" to={`/alarms/${alarmId}/analysis?run=${runId}${caseId ? `&case=${caseId}` : ""}`}>{t("analysis.show")}</Link>;
}
