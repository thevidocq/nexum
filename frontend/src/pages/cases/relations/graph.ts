import type { Severity } from "../../../api/types";
import type { CaseDetail } from "../api";

export type NodeKind = "alarm" | "account" | "host" | "indicator" | "other" | "case";
export interface GraphNode { id: string; kind: NodeKind; label: string; note?: string; severity?: Severity; /** The entity's type and value. */ type?: string; value?: string; /** The alarm or the case. */ ref?: string }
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

/** What ties the alarms of a case: each alarm with its entities, and the linked cases with the entities in common (else
 *  with the alarm that found them, else with the main one). Only what the case already holds: no model is asked. */
export function relationsOf(kase: Pick<CaseDetail, "alarms" | "entities" | "same_attack" | "merge_proposals" | "main_alarm_id">): Graph {
  const alarms = kase.alarms.filter((a) => !a.duplicate_of);
  const inCase = new Set(alarms.map((a) => a.id));
  const nodes: GraphNode[] = alarms.map((a) => ({ id: a.id, kind: "alarm", label: a.ref ?? a.title, note: a.ref ? a.title : undefined, severity: a.severity, ref: a.id }));
  const edges: GraphEdge[] = [];
  const named = new Map<string, string>();
  for (const e of kase.entities) {
    const with_ = e.alarms.filter((id) => inCase.has(id));
    if (!with_.length) continue;
    const kind = kindOf(e.type);
    const id = `${e.type}:${e.value}`;
    const label = shortLabel(kind, e.value);
    nodes.push({ id, kind, label, type: e.type, value: e.value });
    for (const name of [e.value, label]) named.set(name.toLowerCase(), id);
    edges.push(...with_.map((from) => ({ from, to: id })));
  }
  const others = new Map<string, { ref: string; subjects: string[]; alarm?: string | null }>();
  for (const c of kase.same_attack ?? []) others.set(c.case_id, c);
  for (const p of kase.merge_proposals) if (!others.has(p.case_id)) others.set(p.case_id, { ref: p.ref, subjects: p.subjects, alarm: p.alarm_ref });
  for (const [id, c] of others) {
    const common = new Set(c.subjects.flatMap((s) => named.get(s.toLowerCase()) ?? named.get(shortLabel("account", s).toLowerCase()) ?? named.get(shortLabel("host", s).toLowerCase()) ?? []));
    const by = alarms.find((a) => !!c.alarm && a.ref === c.alarm) ?? alarms.find((a) => a.id === kase.main_alarm_id);
    const ties = common.size ? [...common] : by ? [by.id] : [];
    nodes.push({ id: `case:${id}`, kind: "case", label: c.ref, ref: id });
    edges.push(...ties.map((to) => ({ from: `case:${id}`, to, dashed: true })));
  }
  return { nodes, edges };
}

/** A node with those tied to it. */
export function around(graph: Graph, id: string): Set<string> {
  return new Set([id, ...graph.edges.flatMap((e) => (e.from === id ? [e.to] : e.to === id ? [e.from] : []))]);
}
