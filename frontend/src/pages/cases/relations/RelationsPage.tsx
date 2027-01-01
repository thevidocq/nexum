import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { api, isPassing } from "../../../api/client";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import { useAuth } from "../../../auth/AuthContext";
import type { CaseDetail } from "../api";
import { around, type GraphNode, relationsOf } from "./graph";
import { Preview } from "./Preview";
import { RelationGraph } from "./RelationGraph";
import { ReputationDialog } from "./ReputationDialog";

/** What ties the alarms of a case, as a graph: the accounts, hosts and indicators they share and the linked cases. */
export function RelationsPage() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["case", id], queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${id}`) });
  const graph = useMemo(() => q.data && relationsOf(q.data), [q.data]);
  const [picked, pick] = useState<string>();
  const [asked, setAsked] = useState(false);
  const below = useRef<HTMLDivElement>(null);
  // Under the graph: on a small screen it would open out of sight.
  useEffect(() => { if (picked) below.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [picked]);
  if (q.error && !(q.data && isPassing(q.error))) return <ErrorAlert error={q.error} />;
  if (!q.data || !graph) return <div className="muted">{t("common.loading")}</div>;
  const kase = q.data;
  const node = graph.nodes.find((n) => n.id === picked);
  const reputation = node?.kind === "indicator" && can("ai.use");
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
      <section className="panel analysis-main"><RelationGraph graph={graph} picked={picked} tell={tell} onPick={(n) => { pick(n.id); setAsked(true); }} /></section>
      <div ref={below}>{node && !reputation && <Preview key={node.id} kase={kase} node={node} />}</div>
      {reputation && asked && <ReputationDialog kase={kase} node={node} onClose={() => setAsked(false)} />}
    </div>
  );
}
