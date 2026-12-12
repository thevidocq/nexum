import { Fragment, useLayoutEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { AttackEvent, AttackEventStatus, Investigation } from "../../../api/types";
import { formatDateTime, formatTime } from "../../../i18n";
import { graphColumns, graphLinks } from "./attackGraph";
import { isBusy, runsOf } from "./steps";

const STATUSES: AttackEventStatus[] = ["confirmed", "suspected", "ruled_out"];

/** The attack graph of the alarm's current investigation: what happened, hour by hour, from the events of the
 *  latest verdict (each citing the steps that show it), with arrows between events that share an entity; the
 *  hypotheses ruled out apart. Always a tab: when there is nothing to draw, it says why. */
export function AttackGraphTab({ runs, onStep }: { runs: Investigation[]; onStep: (seq: number) => void }) {
  const { t } = useTranslation();
  const latest = runs[0];
  const group = latest ? runsOf(runs, latest.investigation_id).reverse() : [];
  const run = group.find((r) => r.result?.verdict);
  const verdict = run?.result?.verdict;
  const why = !latest ? "none" : !verdict ? (isBusy(latest) ? "running" : "no_verdict")
    : !verdict.events ? "earlier" : null;
  if (why || !verdict?.events) {
    return <section className="panel"><div className="empty">{t(`attack_graph.empty_${why}`)}</div></section>;
  }
  const events = verdict.events;
  const timed = events.filter((e) => e.at && e.status !== "ruled_out");
  const ruledOut = events.filter((e) => e.status === "ruled_out");
  const entities = [...new Set(timed.flatMap((e) => e.entities))];
  return (
    <section className="panel agraph">
      <div className="agraph-head">
        <div><b>{t("attack_graph.title")}</b><span className="muted">{t("attack_graph.summary", {
          when: formatDateTime(run!.finished_at ?? run!.created_at), count: timed.length, ruled: ruledOut.length })}</span></div>
        <div className="agraph-legend">{STATUSES.map((s) => <span key={s} className={`agraph-key ${s}`}>{t(`attack_graph.status_${s}`)}</span>)}</div>
      </div>
      {timed.length === 0
        ? <div className="empty">{t("attack_graph.empty_events")}</div>
        : <Timeline events={timed} onStep={onStep} />}
      {ruledOut.length > 0 && (
        <div className="agraph-ruled"><span className="k">{t("attack_graph.ruled_out")}</span>
          <div className="agraph-ruled-list">{ruledOut.map((e, i) => <Card key={i} e={e} onStep={onStep} />)}</div></div>
      )}
      {entities.length > 0 && (
        <div className="agraph-foot"><span className="k">{t("attack_graph.entities")}</span>
          {entities.map((w) => <span key={w} className="agraph-chip mono">{w}</span>)}</div>
      )}
    </section>
  );
}

function Timeline({ events, onStep }: { events: AttackEvent[]; onStep: (seq: number) => void }) {
  const { t } = useTranslation();
  const board = useRef<HTMLDivElement>(null);
  const [lines, setLines] = useState<{ d: string; status: AttackEventStatus }[]>([]);
  const columns = graphColumns(events);
  const links = graphLinks(events);
  const id = (e: AttackEvent) => events.indexOf(e);
  useLayoutEffect(() => {
    const root = board.current;
    if (!root) return;
    const draw = () => {
      // On a narrow screen the hours stack: no arrows.
      if (getComputedStyle(root).display !== "grid") { setLines([]); return; }
      const r0 = root.getBoundingClientRect();
      setLines(links.flatMap(([from, to]) => {
        const a = root.querySelector(`[data-event="${id(from)}"]`)?.getBoundingClientRect();
        const b = root.querySelector(`[data-event="${id(to)}"]`)?.getBoundingClientRect();
        if (!a || !b) return [];
        if (Math.abs(a.left - b.left) < 4) { // same hour: down the column
          const x = a.left + 18 - r0.left;
          return [{ d: `M${x},${a.bottom - r0.top} L${x},${b.top - r0.top - 6}`, status: to.status }];
        }
        const x1 = a.right - r0.left, y1 = a.top + a.height / 2 - r0.top, x2 = b.left - r0.left - 6, y2 = b.top + b.height / 2 - r0.top;
        const mx = (x1 + x2) / 2;
        return [{ d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`, status: to.status }];
      }));
    };
    draw();
    const ro = new ResizeObserver(draw);
    ro.observe(root);
    return () => ro.disconnect();
  }, [events]); // eslint-disable-line react-hooks/exhaustive-deps
  let day = "";
  return (
    <div className="agraph-board" ref={board}
      style={{ gridTemplateColumns: columns.map((c) => (c.kind === "hour" ? "minmax(210px, 260px)" : "56px")).join(" ") }}>
      <svg className="agraph-lines" aria-hidden>
        <defs>{(["confirmed", "suspected"] as const).map((s) => (
          <marker key={s} id={`agraph-${s}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" className={`agraph-arrow ${s}`} /></marker>))}</defs>
        {lines.map((l, i) => <path key={i} d={l.d} className={`agraph-line ${l.status}`} markerEnd={`url(#agraph-${l.status})`} />)}
      </svg>
      {columns.map((c, i) => {
        if (c.kind === "gap") {
          return <div key={i} className="agraph-col quiet"><div className="agraph-hour mono">{t("attack_graph.gap", { count: c.hours })}</div></div>;
        }
        const d = c.start.toLocaleDateString(undefined, { day: "2-digit", month: "2-digit" });
        const label = (d !== day && day ? `${d} ` : "") + formatTime(c.start.toISOString());
        day = d;
        return (
          <Fragment key={i}>
            <div className="agraph-col">
              <div className="agraph-hour mono">{label}</div>
              {c.events.map((e) => <Card key={id(e)} e={e} n={id(e)} onStep={onStep} />)}
            </div>
          </Fragment>
        );
      })}
    </div>
  );
}

function Card({ e, n, onStep }: { e: AttackEvent; n?: number; onStep: (seq: number) => void }) {
  const { t } = useTranslation();
  return (
    <div className={`agraph-event ${e.status}`} data-event={n}>
      <div className="agraph-event-h"><span className={`agraph-status ${e.status}`}>{t(`attack_graph.status_${e.status}`)}</span>
        <span className="mono muted">{e.at ? formatTime(e.at) : ""}</span></div>
      <div className="agraph-title">{e.title}</div>
      {e.entities.length > 0 && <div className="agraph-who">{e.entities.map((w) => <span key={w} className="agraph-chip mono">{w}</span>)}</div>}
      <div className="agraph-event-f">
        <span className="muted">{e.tactic ? t(`tactic.${e.tactic}`) : ""}</span>
        <span>{e.steps.map((s) => (
          <button key={s} type="button" className="link-btn" onClick={() => onStep(s)}>{t("attack_graph.step", { n: s })}</button>))}</span>
      </div>
    </div>
  );
}
