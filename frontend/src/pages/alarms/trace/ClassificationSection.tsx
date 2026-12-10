import { useTranslation } from "react-i18next";
import type { InvestigationStep } from "../../../api/types";
import { MentisBlock } from "./MentisBlock";
import { TraceSection } from "./Sections";

/** 1 · Classification in two columns: on the left the hypothesis (category, proposed severity, the reading) and why,
 *  with what Mentis said when it was consulted; on the right the questions the screening has to verify. */
export function ClassificationSection({ step, context, anchor }: {
  step: InvestigationStep; context: InvestigationStep[]; anchor?: string;
}) {
  const { t } = useTranslation();
  const d = step.data;
  const mentis = d.context ?? context[0]?.data;
  const questions: string[] = d.questions ?? [];
  return (
    <TraceSection title={t("investigation.phase_classification")} time={step.created_at} id={anchor}>
      <div className="trace-cls">
        <div>
          <div className="trace-label">{t("investigation.cls_hypothesis")}</div>
          <div className="trace-cls-meta">
            <b>{t(`category.${d.category}`)}</b>
            {d.severity && <><span className="sep">·</span>{t("investigation.triage_severity", { severity: t(`severity.${d.severity}`) })}</>}
          </div>
          {d.hypothesis && <p className="trace-hypothesis">{d.hypothesis}</p>}
          {!d.classified && <div className="hint">{t("investigation.triage_default")}</div>}
          {d.rationale && (
            <>
              <div className="trace-label">{t("investigation.cls_rationale")}</div>
              <p className="trace-rationale">{d.rationale}</p>
            </>
          )}
          {mentis && <MentisBlock context={mentis} label={t("investigation.mentis_in_classification")} />}
        </div>
        <div>
          <div className="trace-label">{t("investigation.cls_questions", { count: questions.length })}</div>
          {questions.length > 0 ? <ol className="trace-questions">{questions.map((q, i) => <li key={i}>{q}</li>)}</ol>
            : <div className="hint">{t("investigation.cls_no_questions")}</div>}
        </div>
      </div>
    </TraceSection>
  );
}
