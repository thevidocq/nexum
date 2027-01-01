import type { Severity } from "../../api/types";
import type { CaseDetail } from "../cases/api";

export type NodeKind = "alarm" | "account" | "host" | "indicator" | "other" | "case";
export interface GraphNode { id: string; kind: NodeKind; label: string; note?: string; severity?: Severity; /** The entity's type and value. */ type?: string; value?: string; /** The alarm or the case. */ ref?: string; /** Of what opens (a linked case, an entity of an alarm): its alarms are shown. */ open?: boolean;
  /** Of an entity of an alarm: how many other alarms it is in. */ count?: number; /** The alarm the graph is about. */ main?: boolean; /** Of an alarm, when its events began; of the case, when it was created. */ at?: string; /** The case the graph is about. */ own?: boolean }
/** `dashed`: with another case. */
export interface GraphEdge { from: string; to: string; dashed?: boolean }
export interface Graph { nodes: GraphNode[]; edges: GraphEdge[] }

const KIND: Record<string, NodeKind> = { account: "account", user: "account", mailbox: "account", host: "host", device: "host", ip: "indicator",
  url: "indicator", domain: "indicator", dns: "indicator", dnsresolution: "indicator", file_hash: "indicator", filehash: "indicator" };
export const kindOf = (type: string): NodeKind => KIND[type] ?? "other";

/** The name without its domain, as in the names of the cases: "e.russo@osl.it" and "OSL-DC01.osl.local" are "e.russo" and "OSL-DC01". */
export function shortLabel(kind: NodeKind, value: string): string {
  if (kind === "account") return value.split("\\").pop()!.split("@")[0] || value;
  return kind === "host" && !/^[\d.:]+$/.test(value) ? value.split(".")[0] : value;
}

type Tied = Pick<CaseDetail, "id" | "alarms" | "entities">;
/** An entity is the same in two cases when its type and value are, whatever the case of the letters. */
export const entityId = (e: { type: string; value: string }) => `${e.type}:${e.value.toLowerCase()}`;
const caseId = (id: string) => `case:${id}`;

/** What ties the alarms of a case: the case itself, each alarm with its entities, and the linked cases with the entities in common (else
 *  with the alarm that found them, else with the main one). `opened`: the linked cases that show their alarms too, each
 *  tied to its case and to the entities already there; an entity of theirs is added when it ties two alarms or more.
 *  Only what the cases already hold: no model is asked. */
export function relationsOf(kase: Tied & Pick<CaseDetail, "same_attack" | "merge_proposals" | "main_alarm_id" | "ref" | "created_at">, opened: Tied[] = []): Graph {
  const shown = new Set<string>();
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];
  const addAlarms = (of: Tied) => of.alarms.filter((a) => !a.duplicate_of && !shown.has(a.id)).map((a) => {
    shown.add(a.id);
    nodes.push({ id: a.id, kind: "alarm", label: a.ref ?? a.title, note: a.ref ? a.title : undefined, severity: a.severity, ref: a.id, at: a.first_event_at });
    return a.id;
  });
  addAlarms(kase);
  nodes.push({ id: caseId(kase.id), kind: "case", label: kase.ref, ref: kase.id, at: kase.created_at, own: true });
  const ofOpened = opened.flatMap((c) => addAlarms(c).map((from) => ({ from, to: caseId(c.id) })));
  const entities = new Map<string, { type: string; value: string; own: boolean; alarms: Set<string> }>();
  for (const c of [kase, ...opened]) for (const e of c.entities) {
    const alarms = e.alarms.filter((id) => shown.has(id));
    if (!alarms.length) continue;
    const known = entities.get(entityId(e)) ?? { type: e.type, value: e.value, own: c === kase, alarms: new Set<string>() };
    alarms.forEach((id) => known.alarms.add(id));
    entities.set(entityId(e), known);
  }
  const named = new Map<string, string>();
  for (const [id, e] of entities) {
    if (!e.own && e.alarms.size < 2) continue;
    const kind = kindOf(e.type);
    const label = shortLabel(kind, e.value);
    nodes.push({ id, kind, label, type: e.type, value: e.value });
    if (e.own) for (const name of [e.value, label]) named.set(name.toLowerCase(), id);
    edges.push(...[...e.alarms].map((from) => ({ from, to: id })));
  }
  const others = new Map<string, { ref: string; subjects: string[]; alarm?: string | null }>();
  for (const c of kase.same_attack ?? []) others.set(c.case_id, c);
  for (const p of kase.merge_proposals) if (!others.has(p.case_id)) others.set(p.case_id, { ref: p.ref, subjects: p.subjects, alarm: p.alarm_ref });
  for (const [id, c] of others) {
    const common = new Set(c.subjects.flatMap((s) => named.get(s.toLowerCase()) ?? named.get(shortLabel("account", s).toLowerCase()) ?? named.get(shortLabel("host", s).toLowerCase()) ?? []));
    const by = kase.alarms.find((a) => !!c.alarm && a.ref === c.alarm && shown.has(a.id)) ?? kase.alarms.find((a) => a.id === kase.main_alarm_id);
    const ties = common.size ? [...common] : by ? [by.id] : [];
    nodes.push({ id: caseId(id), kind: "case", label: c.ref, ref: id, open: opened.some((o) => o.id === id) });
    edges.push(...ties.map((to) => ({ from: caseId(id), to, dashed: true })));
  }
  return { nodes, edges: [...edges, ...ofOpened.filter((e) => nodes.some((n) => n.id === e.to))] };
}

/** The entity of a node in a case. */
export const entityIn = (kase: Tied, node: GraphNode) => kase.entities.find((e) => entityId(e) === node.id);

/** A node with those tied to it. */
export function around(graph: Graph, id: string): Set<string> {
  return new Set([id, ...graph.edges.flatMap((e) => (e.from === id ? [e.to] : e.to === id ? [e.from] : []))]);
}
