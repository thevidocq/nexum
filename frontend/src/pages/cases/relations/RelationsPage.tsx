import { useQueries, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { api, isPassing } from "../../../api/client";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import type { CaseDetail } from "../api";
import { around, type GraphNode, relationsOf } from "./graph";
import { Preview } from "./Preview";
import { RelationGraph } from "./RelationGraph";

/** What ties the alarms of a case, as a graph: the accounts, hosts and indicators they share and the linked cases. A linked
 *  case opens into its alarms with a click, and closes with another. */
export function RelationsPage() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const q = useQuery({ queryKey: ["case", id], queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${id}`) });
  const [open, setOpen] = useState<string[]>([]);
  const linked = useQueries({
    queries: open.map((x) => ({ queryKey: ["case", x], queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${x}`) })),
    combine: (all) => all.flatMap((x) => x.data ?? []),
  });
  const graph = useMemo(() => q.data && relationsOf(q.data, linked), [q.data, linked]);
  const [picked, pick] = useState<string>();
  const below = useRef<HTMLDivElement>(null);
  // Under the graph: on a small screen it would open out of sight. Not for a case: its alarms come out in the graph.
  useEffect(() => { if (picked && !picked.startsWith("case:")) below.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [picked]);
  const choose = (n: GraphNode) => {
    pick(n.id);
    if (n.kind === "case") setOpen((o) => (!o.includes(n.ref!) ? [...o, n.ref!] : n.id === picked ? o.filter((x) => x !== n.ref) : o));
  };
  if (q.error && !(q.data && isPassing(q.error))) return <ErrorAlert error={q.error} />;
  if (!q.data || !graph) return <div className="muted">{t("common.loading")}</div>;
  const kase = q.data;
  const node = graph.nodes.find((n) => n.id === picked);
  const count = (n: GraphNode) => [...around(graph, n.id)].filter((x) => graph.nodes.some((y) => y.id === x && y.kind === "alarm")).length;
  const tell = (n: GraphNode) => n.kind === "alarm" ? `${t("relations.alarm")} ${n.label}${n.note ? ` · ${n.note}` : ""} · ${t(`severity.${n.severity}`)}`
    : n.kind === "case" ? `${t("relations.linked_case")} ${n.label}`
      : `${t(`entity.${n.type}`, { defaultValue: n.type })} ${n.value} · ${t("cases.alarms_n", { count: count(n) })}`;
  return (
    <div className="analysis relations">
      <div className="analysis-head">
        <div className="analysis-title">
          <div className="crumb">{t("cases.title")} / <Link className="mono" to={`/cases/${id}`}>{kase.ref}</Link> / {t("relations.crumb")}</div>
          <h1>{t("relations.title", { ref: kase.ref })}</h1>
          <div className="muted">{kase.organization}</div>
        </div>
        <Link className="btn analysis-back" to={`/cases/${id}`}><Icon name="arrow-left" size={15} /> {t("analysis.back_case")}</Link>
      </div>
      <ErrorAlert error={q.error} />
      <section className="panel analysis-main"><RelationGraph graph={graph} picked={picked} tell={tell} onPick={choose} /></section>
      <div ref={below}>{node && <Preview key={node.id} cases={[kase, ...linked]} node={node} />}</div>
    </div>
  );
}
