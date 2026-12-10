import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { InvestigationStep } from "../../../api/types";
import { formatTime } from "../../../i18n";
import { MentisBlock } from "./MentisBlock";

/** A phase of the trace: a header strip with its title, an optional count and time, and its content. */
export function TraceSection({ title, count, time, children, id }: {
  title: string; count?: string; time?: string; children: ReactNode; id?: string;
}) {
  return (
    <section className="trace-sec" id={id}>
      <div className="trace-sec-head">{title}{count && <span className="count">{count}</span>}{time && <time>{formatTime(time)}</time>}</div>
      <div className="trace-sec-body">{children}</div>
    </section>
  );
}

/** The analyst's follow-up request that opened a run. */
export function RequestSection({ step }: { step: InvestigationStep }) {
  const { t } = useTranslation();
  return (
    <TraceSection title={t("investigation.phase_request")} time={step.created_at}>
      <div className="trace-request"><span className="muted">{step.data.by}</span> {step.data.text}</div>
    </TraceSection>
  );
}

/** 3 · Verdict: the outcome in one line (the full verdict is in the card above) and what Mentis said about what
 *  emerged from the logs. */
export function VerdictSection({ step, enrichment, cited, anchors }: {
  step?: InvestigationStep; enrichment: InvestigationStep[]; cited: Map<number, number>; anchors: boolean;
}) {
  const { t } = useTranslation();
  const d = step?.data;
  return (
    <TraceSection title={t("investigation.phase_verdict")} time={step?.created_at} id={anchors && step ? `step-${step.seq}` : undefined}>
      {d && (
        <div className="trace-verdict">
          <b>{d.outcome ? t(`outcome.${d.outcome}`) : t("investigation.undetermined")}</b>
          <span className="sep">·</span>{t("investigation.confidence", { n: Math.round((d.confidence ?? 0) * 100) })}
        </div>
      )}
      {enrichment.map((m) => (
        <MentisBlock key={m.seq} id={anchors ? `step-${m.seq}` : undefined} context={m.data} evidence={cited.get(m.seq)}
          label={t("investigation.mentis_in_verdict", { n: m.seq })} time={formatTime(m.created_at)} />
      ))}
    </TraceSection>
  );
}
