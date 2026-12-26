import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { CaseAnalysis } from "../../../api/types";
import { analysisOutcome } from "./StepTable";

/** The investigations of the case's other alarms, made before the case's own: where each one is, with a link to it. */
export function CaseAnalyses({ analyses }: { analyses: CaseAnalysis[] }) {
  const { t } = useTranslation();
  const state = (a: CaseAnalysis) => a.status === "succeeded" ? analysisOutcome(a, t)
    : a.status === "queued" ? t("investigation.out_queued") : a.status === "running" ? t("investigation.out_running")
      : t(a.error_code === "stopped" ? "investigation.out_stopped" : "investigation.out_failed");
  return (
    <ul className="case-analyses">
      {analyses.map((a) => (
        <li key={a.run_id}>
          <Link to={`/alarms/${a.alarm_id}`}>{a.ref && <span className="mono">{a.ref}</span>} {a.title}</Link>
          <span className={a.status === "failed" ? "danger-text" : a.status === "succeeded" ? undefined : "muted"}>{state(a)}</span>
        </li>
      ))}
    </ul>
  );
}
