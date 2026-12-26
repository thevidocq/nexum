import { Fragment } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { CaseAlarmLine } from "../../../api/types";
import { Markdown } from "../../../components/Markdown";

/** The rationale of a case's classification: one line per alarm, with what it turned out to be and why. */
export function CaseAlarmLines({ alarms }: { alarms: CaseAlarmLine[] }) {
  const { t } = useTranslation();
  const outcome = (a: CaseAlarmLine) => a.outcome ? t(`outcome.${a.outcome}`)
    : a.analysed ? t("investigation.undetermined") : t("investigation.alarm_to_verify");
  return (
    <ul className="case-lines">
      {alarms.map((a) => {
        const title = <>{a.ref && <span className="mono">{a.ref}</span>} {a.title}</>;
        const notes = [a.main && t("investigation.alarm_main"), a.with?.length && t("investigation.alarm_with", { refs: a.with.join(", ") })].filter(Boolean);
        return (
          <li key={a.alarm_id}>
            <div>{a.main ? <b>{title}</b> : <Link to={`/alarms/${a.alarm_id}`}>{title}</Link>}
              {notes.map((n, i) => <Fragment key={i}><span className="sep">·</span><span className="muted">{n}</span></Fragment>)}
              <span className="sep">·</span><b>{outcome(a)}</b></div>
            {a.why && <Markdown text={a.why} />}
          </li>
        );
      })}
    </ul>
  );
}
