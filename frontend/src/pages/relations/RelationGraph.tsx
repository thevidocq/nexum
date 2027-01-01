import { useRef, useState, type PointerEvent } from "react";
import { useTranslation } from "react-i18next";
import { Icon, iconPath } from "../../components/Icon";
import { usePhone } from "../../components/usePhone";
import { around, type Graph, type GraphNode, type NodeKind } from "./graph";
import { usePlaces } from "./usePlaces";

const ICON: Record<NodeKind, string> = { alarm: "bell", account: "user", host: "monitor", indicator: "globe", other: "file", case: "layers" };
const STEP = 1.35, MAX = 6, READABLE = 1250;

/** The graph: alarms (the ring has the colour of the severity) and what ties them. A click selects a node and lights its
 *  ties. Each node can be moved; zoomed in, the graph is dragged too. `tell`: what a node is, for its tooltip and for screen readers. */
export function RelationGraph({ graph, picked, onPick, tell }: {
  graph: Graph; picked?: string; onPick: (n: GraphNode) => void; tell: (n: GraphNode) => string;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const { at, box, moved, move, tidy } = usePlaces(graph, phone);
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
  const notes = !phone && w <= READABLE; // in a large graph the names of the alarms come when it is zoomed
  const small = phone ? { alarm: 11, entity: 16 } : { alarm: 13, entity: 19 };
  return (
    <div className="relations-graph">
      <svg ref={svg} className={view.zoom > 1 ? "zoomed" : undefined} role="group" aria-label={t("relations.graph")}
        viewBox={`${box.x + (box.width - w) / 2 + view.x} ${box.y + (box.height - h) / 2 + view.y} ${w} ${h}`}
        onPointerDown={(e) => press(e)} onPointerMove={drags}
        onClickCapture={(e) => { if (drag.current?.moved) e.stopPropagation(); drag.current = undefined; }}>
        {graph.edges.map((e) => {
          const a = at[e.from], b = at[e.to];
          return <line key={`${e.from} ${e.to}`} className={`${e.dashed ? "dashed" : ""}${e.from === picked || e.to === picked ? " on" : ""}`}
            x1={a.x} y1={a.y} x2={b.x} y2={b.y} />;
        })}
        {graph.nodes.map((n) => {
          const r = n.kind === "alarm" ? small.alarm : small.entity;
          const scale = (r * 1.06) / 24;
          return (
            <g key={n.id} className={`node ${n.kind} ${n.severity ?? ""}${n.id === picked ? " picked" : ""}${near?.has(n.id) ? " near" : ""}${n.open ? " open" : ""}${n.main ? " main" : ""}`}
              transform={`translate(${at[n.id].x} ${at[n.id].y})`} role="button" tabIndex={0} aria-pressed={n.id === picked} aria-expanded={n.kind === "case" || n.count ? !!n.open : undefined} aria-label={tell(n)}
              onPointerDown={(e) => press(e, n.id)} onClick={() => onPick(n)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(n); } }}>
              <title>{tell(n)}</title>
              <circle className="touch" r={r + 9} />
              {n.id === picked && <circle className="halo" r={r + 4} />}
              <circle className="ring" r={r} />
              <path className="ico" d={iconPath(ICON[n.kind])} transform={`translate(${-12 * scale} ${-12 * scale}) scale(${scale})`} />
              <text y={r + (n.id === picked ? 19 : 15)}>{cut(n.label, phone ? 22 : 30)}</text>
              {!!n.count && <text className="note" y={r + (n.id === picked ? 34 : 30)}>{t("cases.alarms_n", { count: n.count })}</text>}
              {n.note && notes && <text className="note" y={r + (n.id === picked ? 34 : 30)}>{cut(n.note, 26)}</text>}
            </g>
          );
        })}
      </svg>
      <div className="relations-zoom">
        {moved && <button type="button" className="link-btn" onClick={tidy}>{t("relations.tidy")}</button>}
        <button type="button" className="icon-btn" aria-label={t("relations.zoom_in")} title={t("relations.zoom_in")} disabled={view.zoom >= MAX} onClick={() => zoom(STEP)}><Icon name="plus" size={15} /></button>
        <button type="button" className="icon-btn" aria-label={t("relations.zoom_out")} title={t("relations.zoom_out")} disabled={view.zoom <= 1} onClick={() => zoom(1 / STEP)}><Icon name="minus" size={15} /></button>
      </div>
    </div>
  );
}

const cut = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s);
