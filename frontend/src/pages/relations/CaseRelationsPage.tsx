import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams, useSearchParams } from "react-router-dom";
import { api, isPassing } from "../../api/client";
import { ErrorAlert } from "../../components/Feedback";
import type { CaseDetail } from "../cases/api";
import { type GraphNode, relationsOf } from "./graph";
import { CasePreview, Preview } from "./Preview";
import { RelationsView } from "./RelationsView";

/** What ties the alarms of a case, as a graph: the accounts, hosts and indicators they share and the linked cases. A linked
 *  case opens into its alarms with a click, and closes with another. `?alarm=`: the one selected at first; with none, the case
 *  itself is told under the graph. */
export function CaseRelationsPage() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const q = useQuery({ queryKey: ["case", id], queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${id}`) });
  const [open, setOpen] = useState<string[]>([]);
  const linked = useQueries({
    queries: open.map((x) => ({ queryKey: ["case", x], queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${x}`) })),
    combine: (all) => all.flatMap((x) => x.data ?? []),
  });
  const graph = useMemo(() => q.data && relationsOf(q.data, linked), [q.data, linked]);
  const first = params.get("alarm") ?? undefined;
  const [picked, pick] = useState(first);
  const choose = (n: GraphNode) => {
    pick(n.own ? undefined : n.id); // the case itself: its summary, as with nothing selected
    if (n.kind === "case" && !n.own) setOpen((o) => (!o.includes(n.ref!) ? [...o, n.ref!] : n.id === picked ? o.filter((x) => x !== n.ref) : o));
  };
  if (q.error && !(q.data && isPassing(q.error))) return <ErrorAlert error={q.error} />;
  if (!q.data || !graph) return <div className="muted">{t("common.loading")}</div>;
  const node = graph.nodes.find((n) => n.id === picked);
  return (
    <RelationsView section={t("cases.title")} of={{ ref: q.data.ref, to: `/cases/${id}` }} organization={q.data.organization} back={t("analysis.back_case")}
      error={q.error} graph={graph} picked={node} onPick={choose}
      changed={picked !== first || open.length > 0} onReset={() => { pick(first); setOpen([]); }}>
      {node ? <Preview key={node.id} cases={[q.data, ...linked]} node={node} /> : <CasePreview id={id} own />}
    </RelationsView>
  );
}
