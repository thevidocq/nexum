// A flow of the guide, written as text in a ```flow block and drawn by components/Flow.tsx:
//
//   lanes: Source, Nexum, Analyst          one row for each who acts
//   a 1.1 bell Alarm raised | what happens  a step: id, lane.column, icon, name, description (`3.4!`: a person decides)
//   a > b                                  an arrow: sideways first, then up or down to b
//   a > b : Reject                         with its condition; back to an earlier step it is dashed
//   a v> b                                 an arrow: down first, then sideways to b

export interface Step { id: string; lane: number; col: number; icon: string; name: string; text: string; person: boolean }
export interface Arrow { from: string; to: string; label: string; downFirst: boolean }
export interface Flow { lanes: string[]; steps: Step[]; arrows: Arrow[] }
export interface Point { x: number; y: number }

export const SIZE = { left: 112, pitch: 98, row: 120, box: 40, center: 48, name: 28 };
const LINE = 16; // characters of a name on one line

export function parseFlow(source: string): Flow {
  const flow: Flow = { lanes: [], steps: [], arrows: [] };
  for (const line of source.split("\n").map((l) => l.trim()).filter(Boolean)) {
    const lanes = /^lanes: (.+)$/.exec(line);
    const step = /^(\w+) (\d+)\.(\d+)(!?) ([\w-]+) ([^|]+)\| (.+)$/.exec(line);
    const arrow = /^(\w+) (v?)> (\w+)(?: : (.+))?$/.exec(line);
    if (lanes) flow.lanes = lanes[1].split(",").map((l) => l.trim());
    else if (step) flow.steps.push({ id: step[1], lane: Number(step[2]) - 1, col: Number(step[3]) - 1, person: !!step[4],
      icon: step[5], name: step[6].trim(), text: step[7].trim() });
    else if (arrow) flow.arrows.push({ from: arrow[1], to: arrow[3], label: arrow[4] ?? "", downFirst: !!arrow[2] });
    else throw new Error(`Not a line of a flow: ${line}`);
  }
  return flow;
}

/** The name of a step on its lines. */
export function nameLines(name: string): string[] {
  const lines: string[] = [];
  for (const word of name.split(" ")) {
    const last = lines[lines.length - 1];
    if (last !== undefined && `${last} ${word}`.length <= LINE) lines[lines.length - 1] = `${last} ${word}`;
    else lines.push(word);
  }
  return lines;
}

export const centerOf = (s: Step): Point => ({ x: SIZE.left + s.col * SIZE.pitch + SIZE.pitch / 2, y: s.lane * SIZE.row + SIZE.center });
export const isBack = (a: Step, b: Step) => b.col < a.col;

/** The corners of an arrow, from the edge of a step to that of the next. */
export function route(a: Step, b: Step, downFirst = false): Point[] {
  const from = centerOf(a), to = centerOf(b), half = SIZE.box / 2, under = half + SIZE.name + 8;
  if (a.lane === b.lane) {
    if (!isBack(a, b)) return [{ x: from.x + half, y: from.y }, { x: to.x - half - 2, y: to.y }];
    const over = from.y - half - 14;
    return [{ x: from.x, y: from.y - half }, { x: from.x, y: over }, { x: to.x, y: over }, { x: to.x, y: to.y - half - 2 }];
  }
  if (downFirst) return [{ x: from.x, y: from.y + under }, { x: from.x, y: to.y }, { x: to.x - half - 2, y: to.y }];
  const down = b.lane > a.lane;
  const end = { x: to.x, y: down ? to.y - half - 2 : to.y + under };
  if (a.col === b.col) return [{ x: from.x, y: down ? from.y + under : from.y - half }, end];
  return [{ x: from.x + (b.col > a.col ? half : -half), y: from.y }, { x: to.x, y: from.y }, end];
}

/** Where the condition of an arrow is written: beside its upright part, else over the arrow. */
export function labelAt(a: Step, b: Step): Point & { anchor: "start" | "middle" } {
  const p = route(a, b), end = p[p.length - 1], before = p[p.length - 2];
  // A way back over the row: near where it starts, clear of what is written on the arrows under it.
  if (a.lane === b.lane) return isBack(a, b) ? { x: p[0].x - 72, y: p[1].y + 15, anchor: "middle" }
    : { x: (p[0].x + end.x) / 2, y: end.y - 7, anchor: "middle" };
  return { x: end.x + 7, y: (before.y + end.y) / 2 + 4, anchor: "start" };
}
