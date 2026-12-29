import { centerOf, labelAt, nameLines, parseFlow, route, SIZE } from "../help/flow";
import { iconPath } from "./Icon";
import { usePhone } from "./usePhone";

/** A flow of the guide (help/flow.ts): a row for each who acts, the steps from left to right; on phones a list from top to
 *  bottom, with the conditions under the step they start from. */
export function Flow({ source }: { source: string }) {
  const phone = usePhone();
  const { lanes, steps, arrows } = parseFlow(source);
  const byId = new Map(steps.map((s) => [s.id, s]));
  const drawn = arrows.map((a) => ({ ...a, a: byId.get(a.from)!, b: byId.get(a.to)! }));
  if (phone) return (
    <ol className="flow-list">
      {steps.map((s) => (
        <li key={s.id} className={s.person ? "person" : undefined}>
          <span className="flow-who">{lanes[s.lane]}</span>
          <strong>{s.name}</strong>
          <span>{s.text}</span>
          {drawn.filter((d) => d.a === s && d.label).map((d) => <span key={d.to} className="flow-if">{d.label} → {d.b.name}</span>)}
        </li>
      ))}
    </ol>
  );
  const width = SIZE.left + (Math.max(...steps.map((s) => s.col)) + 1) * SIZE.pitch + 8, height = lanes.length * SIZE.row;
  const half = SIZE.box / 2;
  return (
    <div className="flow">
      <svg viewBox={`0 0 ${width} ${height}`} width={width} role="img" aria-label={steps.map((s) => s.name).join(", ")}>
        <defs>
          <marker id="flow-tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0 0L8 4L0 8z" />
          </marker>
        </defs>
        {lanes.map((lane, i) => (
          <g key={lane}>
            {i > 0 && <line className="flow-row" x1={0} x2={width} y1={i * SIZE.row} y2={i * SIZE.row} />}
            {nameLines(lane).map((l, n, all) => (
              <text key={l} className="flow-lane" x={16} y={i * SIZE.row + SIZE.center + 4 + (n - (all.length - 1) / 2) * 14}>{l}</text>
            ))}
          </g>
        ))}
        {drawn.map((d) => (
          <path key={d.from + d.to} className={`flow-arrow${steps.indexOf(d.b) < steps.indexOf(d.a) ? " back" : ""}`} markerEnd="url(#flow-tip)"
            d={`M${route(d.a, d.b, d.way).map((p) => `${p.x} ${p.y}`).join("L")}`} />
        ))}
        {drawn.filter((d) => d.label).map((d) => {
          const at = labelAt(d.a, d.b, d.way);
          return <text key={d.from + d.to} className="flow-label" x={at.x} y={at.y} textAnchor={at.anchor}>{d.label}</text>;
        })}
        {steps.map((s) => {
          const c = centerOf(s);
          return (
            <g key={s.id} className={`flow-step${s.person ? " person" : ""}`}>
              <title>{s.text}</title>
              <rect x={c.x - half} y={c.y - half} width={SIZE.box} height={SIZE.box} rx={9} />
              <svg x={c.x - 10} y={c.y - 10} width={20} height={20} viewBox="0 0 24 24"><path d={iconPath(s.icon)} /></svg>
              {nameLines(s.name).map((l, n) => <text key={l} x={c.x} y={c.y + half + 15 + n * 14}>{l}</text>)}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
