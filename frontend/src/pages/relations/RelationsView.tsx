import { type ReactNode, useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { around, type Graph, type GraphNode } from "./graph";
import { RelationGraph } from "./RelationGraph";

/** The page of the relations of an alarm or of a case: the header, the graph and, under it, what is selected or else what the page is about (`children`). */
export function RelationsView({ section, of, organization, back, error, graph, picked, onPick, changed, onReset, children }: {
  section: string; of: { ref: string; to: string }; organization: string | null; back: string; error: Error | null;
  graph: Graph; picked?: GraphNode; onPick: (n: GraphNode) => void; changed: boolean; onReset: () => void; children: ReactNode;
}) {
  const { t } = useTranslation();
  const below = useRef<HTMLDivElement>(null);
  // Under the graph: on a small screen it would open out of sight. Not for what opens: its alarms come out in the graph.
  const shows = picked && picked.open === undefined ? picked.id : undefined;
  useEffect(() => { if (shows) below.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [shows]);
  const alarms = (n: GraphNode) => [...around(graph, n.id)].filter((x) => graph.nodes.some((y) => y.id === x && y.kind === "alarm")).length;
  const tell = (n: GraphNode) => n.kind === "alarm" ? `${t("relations.alarm")} ${n.label}${n.note ? ` · ${n.note}` : ""} · ${t(`severity.${n.severity}`)}`
    : n.kind === "case" ? `${t(n.own ? "investigation.kv_case" : "relations.linked_case")} ${n.label}`
      : `${t(`entity.${n.type}`, { defaultValue: n.type })} ${n.value} · ${n.count === undefined ? t("cases.alarms_n", { count: alarms(n) }) : t("relations.others", { count: n.count })}`;
  return (
    <div className="analysis relations">
      <div className="analysis-head">
        <div className="analysis-title">
          <div className="crumb">{section} / <Link className="mono" to={of.to}>{of.ref}</Link> / {t("relations.crumb")}</div>
          <h1>{t("relations.title", { ref: of.ref })}</h1>
          <div className="muted">{organization}</div>
        </div>
        <Link className="btn analysis-back" to={of.to}><Icon name="arrow-left" size={15} /> {back}</Link>
      </div>
      <ErrorAlert error={error} />
      <section className="panel analysis-main"><RelationGraph graph={graph} picked={picked?.id} tell={tell} onPick={onPick} changed={changed} onReset={onReset} /></section>
      <div ref={below}>{children}</div>
    </div>
  );
}
