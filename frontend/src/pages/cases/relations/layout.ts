import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from "d3-force";
import type { Graph } from "./graph";

export interface Box { x: number; y: number; width: number; height: number }
export interface Placed { at: Record<string, { x: number; y: number }>; box: Box }

const MARGIN = { top: 34, bottom: 50 };
/** Half the room a name takes, in the units of the drawing: the letters shown, at the size of the text. */
const half = (label: string, note: string | undefined, tall: boolean) =>
  Math.max(tall ? 34 : 50, Math.min(label.length, tall ? 22 : 30) * 3.5, tall ? 0 : Math.min(note?.length ?? 0, 26) * 2.9);

/** Where each node goes: those tied are near, none over another (its name included). The same graph always comes out the
 *  same: the forces start from fixed places. `tall`: for a phone, higher than wide. `before`: where the nodes were, when some
 *  are added or removed: they start from there, and the new ones beside the node they are tied to. */
export function layout(graph: Graph, tall: boolean, before: Placed["at"] = {}): Placed {
  const nodes: (SimulationNodeDatum & { id: string; x: number; y: number; room: number })[] = graph.nodes.map((n, i) => {
    const r = 18 * Math.sqrt(i + 0.5), a = i * 2.399963; // a sunflower: no two start together
    const tie = graph.edges.find((e) => (e.from === n.id && before[e.to]) || (e.to === n.id && before[e.from]));
    const from = tie && before[tie.from === n.id ? tie.to : tie.from];
    const start = before[n.id] ?? (from ? { x: from.x + 24 * Math.cos(a), y: from.y + 24 * Math.sin(a) } : { x: r * Math.cos(a), y: r * Math.sin(a) });
    return { id: n.id, ...start, room: half(n.label, n.note, tall) };
  });
  const wide = tall ? 0.1 : 0.035, high = tall ? 0.04 : 0.09;
  forceSimulation(nodes)
    .force("link", forceLink<(typeof nodes)[number], { source: string; target: string }>(graph.edges.map((e) => ({ source: e.from, target: e.to })))
      .id((n) => n.id).distance(tall ? 70 : 105).strength(0.7))
    .force("charge", forceManyBody().strength(tall ? -260 : -520))
    .force("collide", forceCollide<(typeof nodes)[number]>((n) => n.room).iterations(3))
    .force("x", forceX(0).strength(wide)).force("y", forceY(0).strength(high))
    .stop().tick(400);
  const ys = nodes.map((n) => n.y);
  const left = Math.min(0, ...nodes.map((n) => n.x - n.room)) - 8, top = Math.min(0, ...ys) - MARGIN.top;
  const width = Math.max(0, ...nodes.map((n) => n.x + n.room)) + 8 - left, height = Math.max(0, ...ys) + MARGIN.bottom - top;
  // Few nodes are not blown up to fill the page.
  const w = Math.max(width, tall ? 340 : 900), h = Math.max(height, tall ? 300 : 380);
  return { at: Object.fromEntries(nodes.map((n) => [n.id, { x: n.x, y: n.y }])),
    box: { x: left - (w - width) / 2, y: top - (h - height) / 2, width: w, height: h } };
}
