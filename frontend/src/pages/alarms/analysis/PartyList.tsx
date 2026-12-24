import { Fragment, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation } from "../../../api/types";
import { Icon } from "../../../components/Icon";
import { formatDuration } from "../../../i18n";
import type { InvestigationApi } from "../useInvestigation";
import { ExchangeDetail } from "./ExchangeDetail";
import { Outcome } from "./Log";
import { clock, isLost, isOver, type Exchange, type Party } from "./trace";

/** Every exchange with one party, opened from its node on the map: what for, how it ended, how long it took. Each opens
 *  in place, in full. `own`: those of the party, the ones the node counts. */
export function PartyList({ run, party, own, exchanges, t: at, inv, source, names, title, onSelect }: {
  run: Investigation; party: Party; own: Exchange[]; exchanges: Exchange[]; t: number; inv: InvestigationApi; source: string;
  names: Record<Party, string>; title: (e: Exchange) => string; onSelect: (id: number) => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState<number>();
  const box = useRef<HTMLDivElement>(null);
  // The list is under the map: on a small screen it would open out of sight.
  useEffect(() => { box.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [party]);
  const step = (e: Exchange) => run.steps.find((s) => s.seq === e.seq);
  const lost = own.filter((e) => isOver(e, at) && isLost(e)).length;
  return (
    <div className="exchange" ref={box}>
      <div className="exchange-head">
        <b>{names[party]}</b>
        <span className="muted">{t("analysis.requests", { count: own.length })}
          {lost > 0 && <> · <span className="danger-text">{t("analysis.lost", { count: lost })}</span></>}</span>
      </div>
      <div className="party-list">
        <table className="tbl">
          <thead><tr><th className="p-time">{t("analysis.col_time")}</th><th>{t("analysis.col_what")}</th>
            <th className="p-result">{t("analysis.col_result")}</th><th className="p-dur">{t("analysis.col_duration")}</th><th className="p-open" /></tr></thead>
          <tbody>
            {own.map((e) => (
              <Fragment key={e.id}>
                <tr className={e.id === open ? "selected" : undefined} onClick={() => setOpen(e.id === open ? undefined : e.id)}>
                  <td className="mono">{clock(e.from)}</td>
                  <td><button type="button" className="log-what" aria-expanded={e.id === open}>{title(e)}</button></td>
                  <td>{isOver(e, at) ? <Outcome e={e} step={step(e)} /> : <span className="muted">{t("analysis.going_on")}</span>}</td>
                  <td className="mono">{formatDuration(Math.round((isOver(e, at) ? e.to! : at) - e.from))}</td>
                  <td className={`p-open${e.id === open ? " on" : ""}`}><Icon name="chevron" size={14} /></td>
                </tr>
                {e.id === open && <tr className="party-open"><td colSpan={5}>
                  <ExchangeDetail run={run} e={e} exchanges={exchanges} t={at} inv={inv} source={source} names={names} title={title} onSelect={onSelect} bare /></td></tr>}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
