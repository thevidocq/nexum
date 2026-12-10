import { useTranslation } from "react-i18next";
import { Markdown } from "../../../components/Markdown";

export interface MentisContext { question?: string | null; answer?: string | null; sources?: string[]; error_code?: string | null }

/** What Mentis said, inside the part of the trace it belongs to: closed by default, the answer as markdown, the
 *  question asked and the sources. */
export function MentisBlock({ context, label, id, evidence, time, open }: {
  context: MentisContext; label: string; id?: string; evidence?: number; time?: string; open?: boolean;
}) {
  const { t } = useTranslation();
  const n = context.sources?.length ?? 0;
  return (
    <details className="mentis-block" id={id} open={open}>
      <summary>
        <span>{label}</span>
        <span className="muted">{context.answer ? t("investigation.mentis_sources", { count: n })
          : t("investigation.mentis_failed", { reason: t(`errors.${context.error_code}`, { defaultValue: context.error_code ?? "" }) })}</span>
        {evidence !== undefined && <span className="muted">{t("investigation.evidence_n", { n: evidence })}</span>}
        {time && <time className="muted">{time}</time>}
      </summary>
      {context.answer && <Markdown text={context.answer} />}
      {context.question && <div className="hint">{t("investigation.asked", { q: context.question })}</div>}
      {n > 0 && <div className="hint">{t("investigation.sources", { list: context.sources!.join(" · ") })}</div>}
    </details>
  );
}
