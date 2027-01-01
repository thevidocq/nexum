import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router-dom";
import { api, isPassing } from "../../api/client";
import type { Alarm } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { relationsOfAlarm } from "./alarmGraph";
import type { AlarmRelations, AlarmsOfEntity } from "./api";
import { EntityCard } from "./EntityPreview";
import { entityId, type GraphNode } from "./graph";
import { AlarmPreview } from "./Preview";
import { RelationsView } from "./RelationsView";

/** What ties an alarm to the others of its organization, as a graph: its entities, each with how many other alarms it is
 *  in. An entity opens into those alarms with a click, and closes with another. */
export function AlarmRelationsPage() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const at = `/api/v1/alarms/${id}`;
  const q = useQuery({ queryKey: ["alarm", id], queryFn: () => api.get<Alarm>(at) });
  const r = useQuery({ queryKey: ["alarm-relations", id], queryFn: () => api.get<AlarmRelations>(`${at}/relations`) });
  const [open, setOpen] = useState<string[]>([]);
  const values = open.flatMap((n) => r.data?.entities.find((e) => entityId(e) === n) ?? []);
  const opened = useQueries({
    queries: values.map((e) => ({ queryKey: ["alarm-relations", id, e.value], queryFn: () => api.get<AlarmsOfEntity>(`${at}/relations/alarms?value=${encodeURIComponent(e.value)}`) })),
    combine: (all) => ({ error: all.find((x) => x.error)?.error ?? null, pages: all.map((x) => x.data ?? null) }),
  });
  const pages = useMemo(() => Object.fromEntries(values.flatMap((e, i) => (opened.pages[i] ? [[entityId(e), opened.pages[i]!]] : []))), [open, opened.pages]); // eslint-disable-line react-hooks/exhaustive-deps
  const graph = useMemo(() => q.data && r.data && relationsOfAlarm(q.data, r.data, pages), [q.data, r.data, pages]);
  const [picked, pick] = useState<string>();
  const choose = (n: GraphNode) => {
    pick(n.id);
    if (n.count) setOpen((o) => (!o.includes(n.id) ? [...o, n.id] : n.id === picked ? o.filter((x) => x !== n.id) : o));
  };
  const failed = q.error ?? r.error;
  if (failed && !(graph && isPassing(failed))) return <ErrorAlert error={failed} />;
  if (!q.data || !r.data || !graph) return <div className="muted">{t("common.loading")}</div>;
  const node = graph.nodes.find((n) => n.id === picked) ?? graph.nodes.find((n) => n.main)!; // none selected: the alarm itself
  return (
    <RelationsView section={t("alarms.title")} of={{ ref: q.data.external_ref ?? q.data.title, to: `/alarms/${id}` }} organization={q.data.organization.name} back={t("analysis.back")}
      error={failed ?? opened.error} graph={graph} picked={picked ? node : undefined} onPick={choose}
      changed={!!picked || open.length > 0} onReset={() => { pick(undefined); setOpen([]); }}>
      {node.kind === "alarm" ? <AlarmPreview key={node.id} node={node} withCase own={node.main} />
        : <EntityCard key={node.id} node={node} at={at} alarms={pages[node.id]?.items ?? []} total={node.count ?? 0} days={r.data.days}
          list={`/alarms?${new URLSearchParams({ view: "all", related_to: id, related_ref: q.data.external_ref ?? "", q: node.value! })}`} />}
    </RelationsView>
  );
}
