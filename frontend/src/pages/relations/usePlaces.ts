import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Graph } from "./graph";
import { layout, type Placed } from "./layout";

const TIME = 450; // ms of the move from one arrangement to the next
const still = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Where the nodes are drawn. When the graph changes (a case opened or closed) everything moves to the arrangement of
 *  the new one, and what is added comes out of the node it is tied to. In between, each node can be moved by hand;
 *  `tidy` puts them all back. */
export function usePlaces(graph: Graph, tall: boolean) {
  const target = useMemo(() => layout(graph, tall), [graph, tall]);
  const [drawn, draw] = useState<Placed>(target);
  const [moved, setMoved] = useState(false);
  const now = useRef(drawn);
  now.current = drawn;
  const frame = useRef(0);
  const go = useCallback((to: Placed) => {
    cancelAnimationFrame(frame.current);
    setMoved(false);
    if (still() || now.current === to) return draw(to);
    const from = starting(graph, now.current, to), began = performance.now();
    const step = (time: number) => {
      const k = Math.min(1, Math.max(0, (time - began) / TIME));
      if (k === 1) return draw(to);
      draw(between(from, to, 1 - (1 - k) ** 3));
      frame.current = requestAnimationFrame(step);
    };
    draw(from);
    frame.current = requestAnimationFrame(step);
  }, [graph]);
  useEffect(() => go(target), [target, go]);
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  const move = (id: string, dx: number, dy: number) => {
    cancelAnimationFrame(frame.current);
    setMoved(true);
    draw((p) => {
      const n = p.at[id] ?? target.at[id];
      return { ...p, at: { ...target.at, ...p.at, [id]: { x: within(n.x + dx, p.box.x + 24, p.box.width - 48), y: within(n.y + dy, p.box.y + 24, p.box.height - 64) } } };
    });
  };
  // Until the first frame of a new graph is drawn, what is new is where it starts from.
  const at = graph.nodes.every((n) => drawn.at[n.id]) ? drawn.at : starting(graph, drawn, target).at;
  return { at, box: drawn.box, side: target.side, heads: target.heads, spine: target.spine, moved, move, tidy: () => go(target) };
}

const within = (v: number, from: number, size: number) => Math.max(from, Math.min(from + size, v));

/** Each node where it is; a new one where the node it is tied to is. */
function starting(graph: Graph, now: Placed, to: Placed): Placed {
  const tied = (id: string) => graph.edges.flatMap((e) => (e.from === id ? [e.to] : e.to === id ? [e.from] : []));
  const from = (id: string) => {
    const near = tied(id);
    return now.at[id] ?? [...near, ...near.flatMap(tied)].map((x) => now.at[x]).find(Boolean) ?? to.at[id];
  };
  return { ...to, at: Object.fromEntries(graph.nodes.map((n) => [n.id, from(n.id)])), box: now.box };
}

function between(a: Placed, b: Placed, k: number): Placed {
  const mix = (x: number, y: number) => x + (y - x) * k;
  return { ...b, at: Object.fromEntries(Object.entries(b.at).map(([id, p]) => [id, { x: mix((a.at[id] ?? p).x, p.x), y: mix((a.at[id] ?? p).y, p.y) }])),
    box: { x: mix(a.box.x, b.box.x), y: mix(a.box.y, b.box.y), width: mix(a.box.width, b.box.width), height: mix(a.box.height, b.box.height) } };
}
