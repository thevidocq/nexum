import type { Alarm } from "../../api/types";
import type { AlarmRelations, AlarmsOfEntity } from "./api";
import { entityId, type Graph, type GraphEdge, type GraphNode, kindOf, shortLabel } from "./graph";

type Of = Pick<Alarm, "id" | "external_ref" | "title" | "severity"> & Partial<Pick<Alarm, "first_event_at">>;
const alarmNode = (a: { id: string; ref: string | null; title: string; severity: Of["severity"]; first_event_at?: string | null }): GraphNode =>
  ({ id: a.id, kind: "alarm", label: a.ref ?? a.title, note: a.ref ? a.title : undefined, severity: a.severity, ref: a.id, at: a.first_event_at ?? undefined });

/** What ties an alarm to the others: its entities, each with how many other alarms it is in. `opened`: by entity (its
 *  node), the alarms that came out of it, each tied to all the entities it has in common with this one. */
export function relationsOfAlarm(alarm: Of, relations: AlarmRelations, opened: Record<string, AlarmsOfEntity> = {}): Graph {
  const nodes: GraphNode[] = [{ ...alarmNode({ ...alarm, ref: alarm.external_ref }), main: true }];
  const edges: GraphEdge[] = [];
  const shown = new Set<string>([alarm.id]);
  const add = (n: GraphNode) => { if (!shown.has(n.id)) { shown.add(n.id); nodes.push(n); return true; } return false; };
  for (const e of relations.entities) {
    const kind = kindOf(e.type), id = entityId(e);
    if (add({ id, kind, label: shortLabel(kind, e.value), type: e.type, value: e.value, count: e.alarms, open: !!opened[id] })) edges.push({ from: alarm.id, to: id });
  }
  for (const { items } of Object.values(opened)) for (const a of items) {
    if (add(alarmNode(a))) edges.push(...[...new Set(a.shared.map(entityId))].map((to) => ({ from: a.id, to })));
  }
  return { nodes, edges };
}
