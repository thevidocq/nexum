import type { Graph, GraphNode } from "./graph";

export interface Box { x: number; y: number; width: number; height: number }
type Point = { x: number; y: number };
/** The title of a column: a text of `relations`. */
export interface Head { x: number; text: "alarms" | "findings" | "entities" | "linked_cases" | "others_title"; side: Side }
/** Where the name of a node is written. */
export type Side = "left" | "right";
export interface Placed { at: Record<string, Point>; box: Box; side: Record<string, Side>; heads: Head[];
  /** The alarms and the case itself, in time order: a line joins them, as in a timeline. */ spine: string[] }

/** Between a node and the next one in its column. */
const GAP = { tall: 54, wide: 50 };
/** Above the first node, with the titles of the columns, and under the last one. */
const TOP = 62, BOTTOM = 34;

/** Where each node goes: in columns, so that its place says what it is. On the left the alarms by the time of their events, with the
 *  case itself where it was created,
 *  beside them what ties them, each as near as it can be to its alarms; on the right what is of other cases or the other
 *  alarms of an entity. `tall`: for a phone there are two columns, and what would be on the right is under the alarms. */
export function layout(graph: Graph, tall: boolean): Placed {
  const gap = tall ? GAP.tall : GAP.wide;
  const near = neighbours(graph);
  const cases = graph.nodes.filter((n) => n.kind === "case" && !n.own);
  const itself = graph.nodes.filter((n) => n.own);
  const caseOf = (n: GraphNode) => cases.find((c) => graph.edges.some((e) => !e.dashed && e.from === n.id && e.to === c.id));
  const main = graph.nodes.find((n) => n.main);
  const alarms = graph.nodes.filter((n) => n.kind === "alarm").sort(byTime);
  const own = main ? [main] : [...alarms.filter((a) => !caseOf(a)), ...itself].sort(byTime);
  // A linked case with the alarms that came out of it; of an alarm, the others that share something with it.
  const others = main ? [alarms.filter((a) => a !== main)] : cases.map((c) => [c, ...alarms.filter((a) => caseOf(a) === c)]);
  const entities = graph.nodes.filter((n) => n.kind !== "alarm" && n.kind !== "case");
  const aside = others.flat();
  const at: Record<string, Point> = {};
  const column = (list: GraphNode[], x: number, ys: number[]) => list.forEach((n, i) => { at[n.id] = { x, y: ys[i] }; });

  const X = tall ? { own: 104, entity: 212, aside: 104, width: 340 }
    : aside.length ? { own: 330, entity: 620, aside: 900, width: 1180 } : { own: 430, entity: 740, aside: 0, width: 1080 };
  const left = tall ? [...own, ...aside] : own;
  const longest = Math.max(left.length, entities.length, tall ? 0 : aside.length);
  // A short column is spread a little along a longer one, never so much that its lines look far apart.
  const step = (n: number) => n < 2 ? 0 : Math.min(gap * 1.8, Math.max(gap, ((longest - 1) * gap) / (n - 1)));
  const centred = (n: number) => { const s = step(n); return Array.from({ length: n }, (_, i) => i * s + ((longest - 1) * gap - (n - 1) * s) / 2); };
  column(left, X.own, tall ? left.map((_, i) => i * step(left.length) + (i >= own.length ? 20 : 0)) : centred(left.length));
  if (!tall) column(aside, X.aside, centred(aside.length));

  const placed = (n: GraphNode) => [...(near.get(n.id) ?? [])].filter((id) => at[id]);
  const middle = (n: GraphNode) => { const ys = placed(n).map((id) => at[id].y); return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 0; };
  const ordered = untangle(entities.map((n) => ({ n, want: middle(n) })).sort((a, b) => a.want - b.want).map((x) => x.n),
    (n) => placed(n).filter((id) => at[id].x < X.entity).map((id) => at[id].y));
  column(ordered, X.entity, spread(ordered.map(middle), gap));
  // Cases tied to what is beside them: in the order, and at the height, of that.
  if (!tall && !main && aside.length === cases.length) {
    const sorted = cases.map((n) => ({ n, want: heightOf(graph, n, at) })).sort((a, b) => a.want - b.want);
    column(sorted.map((x) => x.n), X.aside, spread(sorted.map((x) => x.want), gap));
  }

  const ys = Object.values(at).map((p) => p.y);
  const top = Math.min(0, ...ys) - TOP;
  const side: Record<string, Side> = Object.fromEntries(graph.nodes.map((n) => [n.id, at[n.id].x === X.own ? "left" : "right"]));
  const heads: Head[] = [{ x: X.own + 13, text: itself.length ? "findings" : "alarms", side: "left" }, { x: X.entity - 13, text: "entities", side: "right" }];
  if (!tall && aside.length) heads.push({ x: X.aside - 13, text: main ? "others_title" : "linked_cases", side: "right" });
  return { at, side, spine: itself.length ? own.map((n) => n.id) : [], heads: graph.nodes.length ? heads : [], box: { x: 0, y: top, width: X.width, height: Math.max(0, ...ys) + BOTTOM - top } };
}

const byTime = (a: GraphNode, b: GraphNode) => (a.at ? Date.parse(a.at) : Infinity) - (b.at ? Date.parse(b.at) : Infinity) || 0;

function neighbours(graph: Graph): Map<string, Set<string>> {
  const out = new Map(graph.nodes.map((n) => [n.id, new Set<string>()]));
  for (const e of graph.edges) { out.get(e.from)?.add(e.to); out.get(e.to)?.add(e.from); }
  return out;
}

const heightOf = (graph: Graph, n: GraphNode, at: Record<string, Point>) => {
  const ys = graph.edges.filter((e) => e.from === n.id).map((e) => at[e.to].y);
  return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 0;
};

/** How many of their lines cross when `a` is above `b`: `ys` are the heights of what each is tied to. */
const crossings = (a: number[], b: number[]) => a.reduce((n, y) => n + b.filter((z) => z < y).length, 0);

/** The same column with fewer crossing lines: two that follow one another change place as long as it helps. */
export function untangle<T>(list: T[], ties: (x: T) => number[]): T[] {
  const out = [...list], ys = new Map(list.map((x) => [x, ties(x)]));
  for (let again = true; again;) {
    again = false;
    for (let i = 0; i + 1 < out.length; i++) {
      const a = ys.get(out[i])!, b = ys.get(out[i + 1])!;
      if (crossings(b, a) < crossings(a, b)) { [out[i], out[i + 1]] = [out[i + 1], out[i]]; again = true; }
    }
  }
  return out;
}

/** The heights nearest to those wanted, in this order and at least `gap` apart. */
export function spread(want: number[], gap: number): number[] {
  const down: number[] = [], up: number[] = [];
  want.forEach((y, i) => { down[i] = i ? Math.max(y, down[i - 1] + gap) : y; });
  for (let i = want.length - 1; i >= 0; i--) up[i] = i < want.length - 1 ? Math.min(want[i], up[i + 1] - gap) : want[i];
  return want.map((_, i) => (down[i] + up[i]) / 2);
}
