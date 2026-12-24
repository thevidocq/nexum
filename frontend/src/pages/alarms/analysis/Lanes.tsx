import { useTranslation } from "react-i18next";
import { formatDuration } from "../../../i18n";
import { usePhone } from "../../../components/usePhone";
import { begunAt, clock, isOver, ticks, type Exchange, type Party } from "./trace";

/** One row for each party and a block for each exchange, as long as it took: where the time went. */
export function Lanes({ exchanges, t: at, total, parties, names, title, selected, onSelect }: {
  exchanges: Exchange[]; t: number; total: number; parties: Party[]; names: Record<Party, string>; title: (e: Exchange) => string;
  selected?: number; onSelect: (id: number) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const pc = (ms: number) => `${(Math.min(ms, total) / total) * 100}%`;
  const begun = begunAt(exchanges, at);
  return (
    <div className="lanes" role="group" aria-label={t("analysis.timeline")}>
      <div className="lane-axis" aria-hidden="true">{ticks(total, phone ? 4 : 10).map((x) => <span key={x} className={x > total * .96 ? "last" : undefined} style={{ left: pc(x) }}>{clock(x)}</span>)}</div>
      {parties.map((p) => (
        <div key={p} className="lane">
          <span className="lane-name">{names[p]}</span>
          <div className="lane-track">
            {begun.filter((e) => e.party === p || (p === "model" && e.party === "alarm")).map((e) => {
              const over = isOver(e, at);
              const end = over ? e.to! : at;
              const label = `${title(e)} · ${formatDuration(Math.round(end - e.from))}`;
              return <button key={e.id} type="button" title={label} aria-label={label} aria-pressed={e.id === selected}
                className={`block${over ? "" : " on"}${over && e.status === "failed" ? " failed" : ""}`}
                style={{ left: pc(e.from), width: pc(end - e.from) }} onClick={() => onSelect(e.id)} />;
            })}
          </div>
        </div>
      ))}
      <div className="lane-now" aria-hidden="true"><i style={{ left: pc(at) }} /></div>
    </div>
  );
}
