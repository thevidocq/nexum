import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from "d3-force";
import type { Graph } from "./graph";

export interface Box { x: number; y: number; width: number; height: number }
export interface Placed { at: Record<string, { x: number; y: number }>; box: Box }

const MARGIN = { top: 34, bottom: 50 };
/** Half the room a name takes, in the units of the drawing: the letters shown, at the size of the text. */
const half = (label: string, note: string | undefined, tall: boolean) =>
  Math.max(tall ? 34 : 50, Math.min(label.length, tall ? 22 : 30) * 3.5, tall ? 0 : Math.min(note?.length ?? 0, 26) * 2.9);

type Node = SimulationNodeDatum & { id: string; x: number; y: number; room: number };
type Point = { x: number; y: number };

/** Where each node goes: those tied are near, none over another (its name included). Several arrangements are tried and the
 *  one that reads best is kept (`tangle`). The same graph always comes out the same: they start from fixed places.
 *  `tall`: for a phone, higher than wide. */
export function layout(graph: Graph, tall: boolean): Placed {
  let best: Node[] = [], least = Infinity;
  for (let k = 0; k < tries(graph.nodes.length) && least > 0; k++) {
    const nodes = arrange(graph, tall, k);
    const t = tangle(graph, nodes);
    if (t < least) [best, least] = [nodes, t];
  }
  const ys = best.map((n) => n.y);
  const left = Math.min(0, ...best.map((n) => n.x - n.room)) - 8, top = Math.min(0, ...ys) - MARGIN.top;
  const width = Math.max(0, ...best.map((n) => n.x + n.room)) + 8 - left, height = Math.max(0, ...ys) + MARGIN.bottom - top;
  // Few nodes are not blown up to fill the page.
  const w = Math.max(width, tall ? 340 : 900), h = Math.max(height, tall ? 300 : 380);
  return { at: Object.fromEntries(best.map((n) => [n.id, { x: n.x, y: n.y }])),
    box: { x: left - (w - width) / 2, y: top - (h - height) / 2, width: w, height: h } };
}

/** How many arrangements are tried: fewer in a large graph, where each one takes longer. */
const tries = (nodes: number) => Math.max(2, Math.min(24, Math.round(360 / Math.max(1, nodes))));

/** The `k`-th arrangement: the forces, from a different start. */
function arrange(graph: Graph, tall: boolean, k: number): Node[] {
  const nodes: Node[] = graph.nodes.map((n, i) => {
    const r = 18 * Math.sqrt(((i * (2 * k + 1)) % graph.nodes.length) + 0.5), a = i * 2.399963 + k; // a sunflower: no two start together
    return { id: n.id, x: r * Math.cos(a), y: r * Math.sin(a), room: half(n.label, n.note, tall) };
  });
  const wide = tall ? 0.1 : 0.035, high = tall ? 0.04 : 0.09;
  forceSimulation(nodes)
    .force("link", forceLink<Node, { source: string; target: string }>(graph.edges.map((e) => ({ source: e.from, target: e.to })))
      .id((n) => n.id).distance(tall ? 70 : 105).strength(0.7))
    .force("charge", forceManyBody().strength(tall ? -260 : -520))
    .force("collide", forceCollide<Node>((n) => n.room).iterations(3))
    .force("x", forceX(0).strength(wide)).force("y", forceY(0).strength(high))
    .stop().tick(300);
  return nodes;
}

/** How hard it is to read: the lines that cross, and those that pass over a node they do not tie (worse: they seem to). */
export function tangle(graph: Graph, nodes: (Point & { id: string })[]): number {
  const at = new Map(nodes.map((n) => [n.id, n]));
  const lines = graph.edges.map((e) => ({ ...e, a: at.get(e.from)!, b: at.get(e.to)! }));
  let t = 0;
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    for (let j = i + 1; j < lines.length; j++) {
      const m = lines[j];
      if (m.from !== l.from && m.from !== l.to && m.to !== l.from && m.to !== l.to && cross(l.a, l.b, m.a, m.b)) t += 1;
    }
    for (const n of nodes) if (n.id !== l.from && n.id !== l.to && distance(n, l.a, l.b) < 24) t += 2;
  }
  return t;
}

const side = (a: Point, b: Point, p: Point) => Math.sign((b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x));
const cross = (a: Point, b: Point, c: Point, d: Point) => side(a, b, c) !== side(a, b, d) && side(c, d, a) !== side(c, d, b);
function distance(p: Point, a: Point, b: Point): number {
  const dx = b.x - a.x, dy = b.y - a.y;
  const k = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(p.x - a.x - k * dx, p.y - a.y - k * dy);
}
