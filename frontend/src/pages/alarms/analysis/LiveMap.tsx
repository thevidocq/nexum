import { useTranslation } from "react-i18next";
import { iconPath } from "../../../components/Icon";
import { formatDuration } from "../../../i18n";
import { usePhone } from "../../../components/usePhone";
import { activeAt, begunAt, doneBy, type Exchange, type Party } from "./trace";

const ICON: Partial<Record<Party, string>> = { nexum: "spark", alarm: "bell", model: "spark", check: "review", source: "search",
  related: "layers", knowledge: "file" };
const W = 220, H = 68;
type Place = Record<string, { x: number; y: number }>;

/** The agent at the centre, those it talks to around it. A line is lit while they talk, and a point goes slowly along it:
 *  there with the request, back with the answer. The icon of who is at work gives way to a spinner. */
export function LiveMap({ exchanges, t: at, sides, names, notes, alarms = 1, current, onPick, picked }: {
  exchanges: Exchange[]; t: number; sides: Party[]; names: Record<Party, string>; notes: Partial<Record<Party, string>>;
  /** How many alarms the run assesses. */
  alarms?: number;
  /** What the agent is doing, said on its node. */
  current: string; onPick: (p: Party) => void;
  /** The one whose exchanges are listed. */
  picked?: Party;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const active = new Set(activeAt(exchanges, at).map((e) => e.party));
  const used = new Set(begunAt(exchanges, at).map((e) => e.party));
  const { place, width, height } = phone ? narrow(sides) : wide(sides);
  const others: Party[] = ["alarm", ...sides, "check"];
  // Who is at work: the classification is the agent's, reading the alarm; Nexum's own work is shown on the agent too.
  const works = (p: Party) => (p === "model" ? active.has("model") || active.has("alarm") || active.has("nexum") : p !== "alarm" && active.has(p));
  const since = (p: Party) => Math.floor((at - Math.min(...activeAt(exchanges, at).filter((e) => e.party === p).map((e) => e.from))) / 1000) * 1000;
  const state = (p: Party): string => {
    if (p === "model") return current;
    if (p !== "alarm" && active.has(p)) return `${t("analysis.going_on")} ${formatDuration(since(p))}`;
    const done = doneBy(exchanges, p, at);
    if (!done.count) return t("analysis.not_yet");
    if (p === "alarm") return active.has(p) ? t("analysis.reading") : t("analysis.read", { count: alarms });
    return `${t("analysis.requests", { count: done.count })} · ${formatDuration(done.ms)}`;
  };
  return (
    <svg className="live-map" viewBox={`0 0 ${width} ${height}`} role="group" aria-label={t("analysis.map")}>
      {others.map((p) => {
        const d = line(place, p, phone);
        const on = active.has(p);
        return (
          <g key={p}>
            <path className={`edge${on ? " on" : used.has(p) ? " used" : ""}`} d={d} />
            {on && <circle className="pulse" r={3.5}><animateMotion dur="7s" repeatCount="indefinite" path={d} calcMode="spline"
              keyPoints="0;1;0" keyTimes="0;0.5;1" keySplines=".4 0 .6 1;.4 0 .6 1" /></circle>}
          </g>
        );
      })}
      {(["model", ...others] as Party[]).map((p) => {
        const { x, y } = place[p];
        const on = p === "model" ? active.size > 0 : active.has(p);
        const can = used.has(p);
        const pick = () => can && onPick(p);
        return (
          <g key={p} className={`node${on ? " on" : can ? " used" : ""}${p === picked ? " picked" : ""}`} transform={`translate(${x} ${y})`} role="button" tabIndex={can ? 0 : -1}
            aria-disabled={!can} aria-label={`${names[p]}: ${state(p)}`} onClick={pick}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } }}>
            <rect width={W} height={H} rx={10} />
            {works(p) ? <g className="working" aria-hidden="true"><circle cx={24} cy={24} r={9} /><path d="M24 15a9 9 0 0 1 9 9" /></g>
              : <path className="ico" d={iconPath(ICON[p] ?? "plug")} transform="translate(14 14) scale(.83)" />}
            <text className="name" x={44} y={22}>{cut(names[p], 24)}</text>
            <text className="note" x={44} y={39}>{cut(notes[p] ?? "", 26)}</text>
            <text className="state" x={44} y={notes[p] ? 56 : 39}>{cut(state(p), 27)}</text>
          </g>
        );
      })}
    </svg>
  );
}

const cut = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s);

/** On a wide screen: the alarm on the left, the agent in the middle, whom it asks on the right, the check below it. */
function wide(sides: Party[]) {
  const height = Math.max(300, sides.length * (H + 34) + 10);
  const mid = (height - H) / 2;
  const place: Place = { alarm: { x: 10, y: mid }, model: { x: 430, y: mid }, check: { x: 430, y: height - H - 6 } };
  const gap = sides.length > 1 ? (height - 12 - H) / (sides.length - 1) : 0;
  sides.forEach((p, i) => { place[p] = { x: 870, y: sides.length > 1 ? 6 + i * gap : mid }; });
  if (mid + H + 24 > height - H - 6) place.check.y = mid + H + 30;
  return { place, width: 1100, height: Math.max(height, place.check.y + H + 6) };
}

/** On a phone: the alarm and the check above the agent, whom it asks below it, two in a row. */
function narrow(sides: Party[]) {
  const place: Place = { alarm: { x: 4, y: 4 }, check: { x: 248, y: 4 }, model: { x: 126, y: 118 } };
  sides.forEach((p, i) => {
    const alone = i === sides.length - 1 && i % 2 === 0;
    place[p] = { x: alone ? 126 : i % 2 ? 248 : 4, y: 232 + Math.floor(i / 2) * (H + 22) };
  });
  return { place, width: 472, height: 232 + Math.ceil(sides.length / 2) * (H + 22) - 12 };
}

function line(place: Place, p: Party, phone: boolean): string {
  const a = place.model, b = place[p];
  if (phone) {
    const up = b.y < a.y;
    const y1 = up ? a.y : a.y + H, y2 = up ? b.y + H : b.y;
    const my = (y1 + y2) / 2;
    return `M${a.x + W / 2},${y1}C${a.x + W / 2},${my} ${b.x + W / 2},${my} ${b.x + W / 2},${y2}`;
  }
  if (p === "alarm") return `M${a.x},${a.y + H / 2}L${b.x + W},${b.y + H / 2}`;
  if (p === "check") return `M${a.x + W / 2},${a.y + H}L${b.x + W / 2},${b.y}`;
  const x1 = a.x + W, y1 = a.y + H / 2, y2 = b.y + H / 2;
  return `M${x1},${y1}C${x1 + 110},${y1} ${b.x - 110},${y2} ${b.x},${y2}`;
}
