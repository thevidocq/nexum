import { useTranslation } from "react-i18next";
import type { InvestigationStep } from "../../../api/types";
import { formatTime } from "../../../i18n";
import { MentisBlock } from "./MentisBlock";

/** 1 · Classification: category, severity, questions and Mentis at a glance, the hypothesis, and on demand the
 *  rationale, the questions and the organization's knowledge. */
export function ClassificationSection({ step, context, anchor }: {
  step: InvestigationStep; context: InvestigationStep[]; anchor?: string;
}) {
  const { t } = useTranslation();
  const d = step.data;
  const mentis = d.context ?? context[0]?.data;
  return (
    <section className="trace-sec" id={anchor}>
      <div className="trace-sec-head">{t("investigation.phase_classification")}<time>{formatTime(step.created_at)}</time></div>
      <div className="trace-sec-body">
        <div className="trace-kv">
          <div><span>{t("investigation.kv_category")}</span><b>{t(`category.${d.category}`)}</b></div>
          <div><span>{t("investigation.kv_severity")}</span><b>{d.severity ? t(`severity.${d.severity}`) : "—"}</b></div>
          <div><span>{t("investigation.kv_questions")}</span><b>{d.questions?.length ?? 0}</b></div>
          <div><span>{t("investigation.kv_mentis")}</span>
            <b>{mentis ? mentis.answer ? t("investigation.mentis_sources", { count: mentis.sources?.length ?? 0 }) : t("investigation.kv_no_answer") : "—"}</b></div>
        </div>
        {d.hypothesis && <p className="trace-hypothesis">{d.hypothesis}</p>}
        {!d.classified && <div className="hint">{t("investigation.triage_default")}</div>}
        <details className="trace-more">
          <summary>{t(mentis ? "investigation.more_classification_mentis" : "investigation.more_classification")}</summary>
          {d.rationale && <p className="hint">{d.rationale}</p>}
          {d.questions?.length > 0 && (
            <ol className="triage-questions">{d.questions.map((q: string, i: number) => <li key={i}>{q}</li>)}</ol>
          )}
          {mentis && <MentisBlock context={mentis} label={t("investigation.mentis_in_classification")} open />}
        </details>
      </div>
    </section>
  );
}
