import { useTranslation } from "react-i18next";
import type { Investigation } from "../../../api/types";
import { CitedText } from "../../../components/Citations";
import { Markdown } from "../../../components/Markdown";
import { formatDuration, formatNumber } from "../../../i18n";
import type { InvestigationApi } from "../useInvestigation";
import { MentisFailure, StepDetail } from "../investigation/StepDetail";
import { CaseAlarmLines } from "../investigation/CaseAlarmLines";
import { screeningRows } from "../investigation/steps";
import { CheckNotice } from "../investigation/VerdictCheck";
import { Outcome } from "./Log";
import { askedBy, isOver, type Exchange, type Party } from "./trace";

/** One exchange in full: what the agent asked and what it got, as the investigation keeps it. */
export function ExchangeDetail({ run, e, exchanges, t: at, inv, source, names, title, onSelect, bare }: {
  run: Investigation; e: Exchange; exchanges: Exchange[]; t: number; inv: InvestigationApi; source: string; names: Record<Party, string>;
  title: (e: Exchange) => string; onSelect: (id: number) => void;
  /** Without its heading: under its row in a list, which says the same. */
  bare?: boolean;
}) {
  const { t } = useTranslation();
  const over = isOver(e, at);
  const step = run.steps.find((s) => s.seq === e.seq);
  const tokens = e.input_tokens + e.output_tokens;
  return (
    <div className="exchange">
      {!bare && <div className="exchange-head">
        <b>{title(e)}</b>
        <span className="muted">{[names[e.party], formatDuration(Math.round((over ? e.to! : at) - e.from)), e.model,
          over && tokens > 0 && t("analysis.tokens_in_out", { read: formatNumber(e.input_tokens), written: formatNumber(e.output_tokens) })]
          .filter(Boolean).join(" · ")}{over && <> · <Outcome e={e} step={step} /></>}</span>
      </div>}
      {/* Called, not used as components: declared here they would be new ones at every render, and what is open in them would close. */}
      {over ? content() : pending()}
    </div>
  );

  function pending() {
    const question = step?.kind === "context" ? step.data.question as string : null;
    return <>
      {question && <div className="step-reason"><span className="step-label">{t("investigation.mentis_question")}</span>{question}</div>}
      <p className="muted">{e.party === "nexum" ? t("analysis.prepares_what") : e.party === "model" || e.party === "alarm" ? t("analysis.model_waiting") : t("analysis.answer_waiting", { who: names[e.party] })}</p>
    </>;
  }

  function content() {
    const row = step && screeningRows(run).find((r) => r.step.seq === step.seq);
    if (row) return <StepDetail run={run} row={row} inv={inv} source={source} canAct={false} />;
    if (e.party === "alarm" && step) return <Classification data={step.data} />;
    if (e.party === "knowledge" && step?.data.context) return <Consultation data={step.data.context} />;
    if (e.party === "check") {
      // A verdict sent back is checked twice: the notice is of the last check, the one before led to the correction.
      const last = !exchanges.some((x) => x.party === "check" && x.id > e.id);
      return last ? <CheckNotice check={run.result?.verdict?.check} /> : <p>{t("analysis.sent_back")}</p>;
    }
    if (e.party === "nexum") return <p className="muted">{t("analysis.prepares_what")}</p>;
    if (e.party !== "model" || e.status === "failed") return null;
    const asked = askedBy(exchanges, e, at);
    if (asked.length === 0) return <p>{t(run.result?.verdict ? "analysis.wrote_verdict" : "analysis.no_request")}</p>;
    return <>
      <span className="step-label">{t("analysis.then_asked")}</span>
      <ul className="asked">{asked.map((x) => <li key={x.id}><button type="button" className="link-btn" onClick={() => onSelect(x.id)}>
        {x.party === "check" ? names.check : `${names[x.party]}: ${title(x)}`}</button></li>)}</ul>
    </>;
  }
}

function Classification({ data }: { data: Record<string, any> }) {
  const { t } = useTranslation();
  return <>
    <div className="step-reason"><span className="step-label">{t("investigation.kv_category")}</span>{t(`category.${data.category}`, { defaultValue: data.category ?? "—" })}</div>
    {data.hypothesis && <div className="step-reason"><span className="step-label">{t("investigation.kv_hypothesis")}</span><Markdown text={data.hypothesis} /></div>}
    {data.alarms?.length > 0 && <CaseAlarmLines alarms={data.alarms} />}
    {data.questions?.length > 0 && <div className="step-reason"><span className="step-label">{t("analysis.questions")}</span>
      <ul className="asked">{(data.questions as unknown[]).map((q, i) => <li key={i}>{typeof q === "string" ? q : String((q as { question?: string }).question ?? "")}</li>)}</ul></div>}
  </>;
}

function Consultation({ data }: { data: Record<string, any> }) {
  const { t } = useTranslation();
  return <div className="step-detail">
    <div className="step-reason"><span className="step-label">{t("investigation.mentis_question")}</span>{data.question}</div>
    {data.answer ? <Markdown text={data.answer} /> : <MentisFailure code={data.error_code} detail={data.error_detail} />}
    {data.sources?.length > 0 && <div className="hint"><CitedText text={t("investigation.sources", { list: data.sources.join(" · ") })} /></div>}
  </div>;
}
