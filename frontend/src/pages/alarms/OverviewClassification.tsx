import { useTranslation } from "react-i18next";
import type { Investigation } from "../../api/types";
import { formatDateTime } from "../../i18n";
import { MentisBlock } from "./investigation/MentisBlock";
import { classificationContext, latestClassification } from "./investigation/steps";

/** The AI's first reading of the alarm, from the latest investigation that classified it: category, proposed
 *  severity, one description (the hypothesis and why), and what Mentis said about it when it was consulted. */
export function OverviewClassification({ runs }: { runs: Investigation[] }) {
  const { t } = useTranslation();
  const found = latestClassification(runs);
  if (!found) return null;
  const d = found.step.data;
  const mentis = classificationContext(found.run, found.step);
  const description = [d.hypothesis, d.rationale].filter(Boolean).join(" ");
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("alarm.ai_classification")}<span>{formatDateTime(found.step.created_at)}</span></h3>
      <div className="kv-rows">
        <div className="kv-row"><span className="k">{t("investigation.kv_category")}</span><span className="v">{t(`category.${d.category}`)}</span></div>
        {d.severity && (
          <div className="kv-row"><span className="k">{t("investigation.kv_severity")}</span><span className="v">{t(`severity.${d.severity}`)}</span></div>
        )}
        <div className="kv-row"><span className="k">{t("investigation.kv_description")}</span>
          <span className="v">{description || <span className="muted">{t("investigation.triage_default")}</span>}</span></div>
        {mentis && (
          <div className="kv-row"><span className="k">{t("investigation.kv_mentis")}</span>
            <span className="v"><MentisBlock context={mentis} label={t("investigation.mentis_in_classification")} /></span></div>
        )}
      </div>
    </div>
  );
}
