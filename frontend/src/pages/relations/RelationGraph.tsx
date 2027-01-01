import { useRef, useState, type PointerEvent } from "react";
import { useTranslation } from "react-i18next";
import { Icon, iconPath } from "../../components/Icon";
import { usePhone } from "../../components/usePhone";
import { formatDateTime } from "../../i18n";
import { around, type Graph, type GraphNode, type NodeKind } from "./graph";
import { usePlaces } from "./usePlaces";

const ICON: Record<NodeKind, string> = { alarm: "bell", account: "user", host: "monitor", indicator: "globe", other: "file", case: "layers" };
/** An alarm and what only one alarm has; what ties several is larger. */
const R = { small: 13, large: 17 };
const STEP = 1.35, MAX = 6;

/** The graph, in columns (`layout.ts`): alarms (the ring has the colour of the severity) and what ties them. A click selects a
 *  node and lights its ties, the rest fades. Each node can be moved; zoomed in, the graph is dragged too. `tell`: what a node is, for its tooltip and for screen readers.
 *  *Reset view* undoes what was moved and zoomed, and with `onReset` what the page holds (`changed`: there is something). */
export function RelationGraph({ graph, picked, onPick, tell, changed, onReset }: {
  graph: Graph; picked?: string; onPick: (n: GraphNode) => void; tell: (n: GraphNode) => string; changed: boolean; onReset: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const { at, box, side, heads, spine, moved, move, tidy } = usePlaces(graph, phone);
  const near = picked ? around(graph, picked) : undefined;
  const [view, setView] = useState({ zoom: 1, x: 0, y: 0 });
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; y: number; node?: string; moved: boolean }>();
  const w = box.width / view.zoom, h = box.height / view.zoom;
  /** The part in view never leaves the graph. */
  const inside = (zoom: number, x: number, y: number) => {
    const mx = (box.width - box.width / zoom) / 2, my = (box.height - box.height / zoom) / 2;
    return { zoom, x: Math.max(-mx, Math.min(mx, x)), y: Math.max(-my, Math.min(my, y)) };
  };
  const zoom = (by: number) => setView((v) => inside(Math.max(1, Math.min(MAX, v.zoom * by)), v.x, v.y));
  const press = (e: PointerEvent, node?: string) => {
    e.stopPropagation(); // a node is moved, not the graph under it
    drag.current = e.button === 0 && (node || view.zoom > 1) ? { x: e.clientX, y: e.clientY, node, moved: false } : undefined;
  };
  const drags = (e: PointerEvent) => {
    const from = drag.current;
    const scale = svg.current?.getScreenCTM()?.a;
    if (!from || !scale) return;
    if (!e.buttons) { drag.current = undefined; return; } // let go outside the page
    const dx = e.clientX - from.x, dy = e.clientY - from.y;
    if (!from.moved && Math.hypot(dx, dy) < 4) return; // a click, with a hand that shakes
    if (!from.moved) svg.current!.setPointerCapture(e.pointerId);
    drag.current = { ...from, x: e.clientX, y: e.clientY, moved: true };
    if (from.node) move(from.node, dx / scale, dy / scale);
    else setView((v) => inside(v.zoom, v.x - dx / scale, v.y - dy / scale));
  };
  const node = (id: string) => graph.nodes.find((n) => n.id === id)!;
  const ties = (n: GraphNode) => n.count ?? graph.edges.filter((e) => e.to === n.id && node(e.from).kind === "alarm").length;
  const tying = (n: GraphNode) => n.kind !== "alarm" && n.kind !== "case" && ties(n) > (n.count === undefined ? 1 : 0);
  const name = (n: GraphNode) => cut(n.label, phone ? 16 : 30);
  /** The second line: of an alarm its title, on a phone its time; of an entity its alarms. */
  const note = (n: GraphNode) => n.own ? (phone ? n.at && formatDateTime(n.at) : t("investigation.kv_case")) : n.kind === "alarm" ? (phone ? n.at && formatDateTime(n.at) : n.note && cut(n.note, 40)) : tying(n) ? t("cases.alarms_n", { count: ties(n) }) : undefined;
  /** A line between two nodes: curved, and after the name where the name is on its way. */
  const line = (from: string, to: string) => {
    const [l, r] = at[from].x <= at[to].x ? [from, to] : [to, from];
    const a = at[l], b = at[r];
    if (b.x - a.x < 60) { const bow = side[l] === "left" ? 46 : -46; return `M${a.x} ${a.y} C${a.x + bow} ${a.y} ${b.x + bow} ${b.y} ${b.x} ${b.y}`; }
    const start = side[l] === "right" ? Math.min(a.x + 36 + name(node(l)).length * 7.2, b.x - 40) : a.x, mid = (start + b.x) / 2;
    return `M${start} ${a.y} C${mid} ${a.y} ${mid} ${b.y} ${b.x} ${b.y}`;
  };
  const reset = () => { setView({ zoom: 1, x: 0, y: 0 }); tidy(); onReset(); };
  return (
    <div className="relations-graph">
      <svg ref={svg} className={view.zoom > 1 ? "zoomed" : undefined} role="group" aria-label={t("relations.graph")}
        viewBox={`${box.x + (box.width - w) / 2 + view.x} ${box.y + (box.height - h) / 2 + view.y} ${w} ${h}`}
        onPointerDown={(e) => press(e)} onPointerMove={drags}
        onClickCapture={(e) => { if (drag.current?.moved) e.stopPropagation(); drag.current = undefined; }}>
        {heads.map((h) => <text key={h.text} className={`col ${h.side}`} x={h.x} y={box.y + 22}>{t(`relations.${h.text}`)}</text>)}
        {spine.slice(1).map((id, i) => <path key={`spine ${id}`} className="spine" d={`M${at[spine[i]].x} ${at[spine[i]].y} L${at[id].x} ${at[id].y}`} />)}
        {graph.edges.map((e) => (
          <path key={`${e.from} ${e.to}`} className={`edge${e.dashed ? " dashed" : ""}${e.from === picked || e.to === picked ? " on" : near ? " off" : ""}`} d={line(e.from, e.to)} />
        ))}
        {graph.nodes.map((n) => {
          const entity = n.kind !== "alarm" && n.kind !== "case";
          const r = tying(n) ? R.large : R.small;
          const scale = (r * 1.06) / 24;
          const x = (r + 9) * (side[n.id] === "left" ? -1 : 1), under = note(n);
          const lines = !under ? [] : phone && (n.own || n.kind === "alarm") ? under.split(", ") : [under]; // on a phone the day, then the time
          return (
            <g key={n.id} className={`node ${n.kind} ${side[n.id]} ${n.severity ?? ""}${n.id === picked ? " picked" : ""}${near && !near.has(n.id) && !n.own ? " off" : ""}${entity && !tying(n) ? " single" : ""}${n.open ? " open" : ""}${n.main ? " main" : ""}${n.own ? " own" : ""}`}
              transform={`translate(${at[n.id].x} ${at[n.id].y})`} role="button" tabIndex={0} aria-pressed={n.id === picked} aria-expanded={n.kind === "case" || n.count ? !!n.open : undefined} aria-label={tell(n)}
              onPointerDown={(e) => press(e, n.id)} onClick={() => onPick(n)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(n); } }}>
              <title>{tell(n)}</title>
              <circle className="touch" r={r + 9} />
              {n.id === picked && <circle className="halo" r={r + 4} />}
              <circle className="ring" r={r} />
              <path className="ico" d={iconPath(ICON[n.kind])} transform={`translate(${-12 * scale} ${-12 * scale}) scale(${scale})`} />
              <text x={x} y={lines.length > 1 ? -10 : under ? -2 : 4}>{name(n)}{!phone && n.at && <tspan className="time" dx="7">{formatDateTime(n.at)}</tspan>}</text>
              {lines.map((l, i) => <text key={i} className="note" x={x} y={lines.length > 1 ? 5 + i * 14 : 13}>{l}</text>)}
            </g>
          );
        })}
      </svg>
      <div className="relations-zoom">
        <button type="button" className="icon-btn" aria-label={t("relations.zoom_in")} title={t("relations.zoom_in")} disabled={view.zoom >= MAX} onClick={() => zoom(STEP)}><Icon name="plus" size={15} /></button>
        <button type="button" className="icon-btn" aria-label={t("relations.zoom_out")} title={t("relations.zoom_out")} disabled={view.zoom <= 1} onClick={() => zoom(1 / STEP)}><Icon name="minus" size={15} /></button>
        <button type="button" className="icon-btn" aria-label={t("relations.reset")} title={t("relations.reset")} disabled={!moved && view.zoom === 1 && !changed} onClick={reset}><Icon name="reset" size={15} /></button>
      </div>
    </div>
  );
}

const cut = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s);
