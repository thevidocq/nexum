import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import { SeverityLabel } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import type { LookupRecord } from "../integrations/api";
import { RecordList } from "../integrations/RecordList";
import type { CaseAlarm, CaseDetail } from "../cases/api";
import { formatShort } from "../cases/name";
import { entityIn, type GraphNode } from "./graph";

type Row = Pick<CaseAlarm, "id" | "ref" | "title" | "severity" | "first_event_at">;

interface Reputation {
  answers: { integration: string; product: string | null; records: LookupRecord[]; error: string | null; at: string }[];
  /** A threat intelligence integration of the organization takes this value. */
  can_ask: boolean;
}

/** An entity of the cases shown, with the alarms it is in. */
export function EntityPreview({ cases, node }: { cases: CaseDetail[]; node: GraphNode }) {
  const holders = cases.filter((c) => entityIn(c, node));
  const alarms = holders.flatMap((c) => c.alarms.filter((a) => !a.duplicate_of && entityIn(c, node)!.alarms.includes(a.id)));
  const of = holders[0];
  return <EntityCard node={{ ...node, value: (of && entityIn(of, node)!.value) ?? node.value }} at={`/api/v1/cases/${of?.id}`} alarms={alarms} total={alarms.length} />;
}

/** An entity: of an indicator its reputation, then the alarms it is in. `at`: the alarm or the case asked for the
 *  reputation. `days`: they are the other alarms of this period, the first ones of `total`; `list`: the page with all of them. */
export function EntityCard({ node, at, alarms, total, days, list }: { node: GraphNode; at: string; alarms: Row[]; total: number; days?: number; list?: string }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  return (
    <section className="panel relations-preview">
      <div className="relations-head"><span className="muted">{t(`entity.${node.type}`, { defaultValue: node.type })}</span></div>
      <h2>{node.value}</h2>
      {node.kind === "indicator" && can("ai.use") && <ReputationOf at={`${at}/reputation`} value={node.value!} />}
      <h3 className="pgroup-h">{days ? t("relations.other_alarms", { days }) : t("relations.alarms")}<span>{total}</span>
        {list && alarms.length > 0 && alarms.length < total && <Link className="analysis-link relations-link" to={list}>{t("relations.open_list")}</Link>}</h3>
      {alarms.length > 0 && alarms.length < total && <div className="hint">{t("relations.shown", { shown: alarms.length, total })}</div>}
      {total === 0 ? <p className="muted">{t("relations.no_others")}</p> : <AlarmList alarms={alarms} />}
    </section>
  );
}

/** What the investigations found on the indicator, read at no cost; *Update* asks the services again. */
function ReputationOf({ at, value }: { at: string; value: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const key = ["reputation", at, value];
  const q = useQuery({ queryKey: key, staleTime: Infinity, queryFn: () => api.get<Reputation>(`${at}?value=${encodeURIComponent(value)}`) });
  const ask = useMutation({ mutationFn: () => api.post<Reputation>(at, { value }), onSuccess: (r) => qc.setQueryData(key, r) });
  const answers = q.data?.answers ?? [];
  return (
    <div className="relations-reputation">
      <h3 className="pgroup-h">{t("relations.reputation")}
        {q.data?.can_ask && <button type="button" className="link-btn relations-link" disabled={ask.isPending} onClick={() => ask.mutate()}>
          {t(ask.isPending ? "relations.asking" : answers.length ? "relations.update" : "relations.ask")}</button>}</h3>
      <ErrorAlert error={q.error ?? ask.error} />
      {q.isLoading && <p className="muted">{t("common.loading")}</p>}
      {q.data && answers.length === 0 && <p className="muted">{t(q.data.can_ask ? "relations.not_asked" : "relations.no_service")}</p>}
      {answers.map((a) => (
        <section key={a.integration}>
          <div className="hint">{t("relations.source", { product: a.product ?? a.integration, when: formatDateTime(a.at) })}</div>
          {a.error ? <p className="danger-text">{a.error}</p> : a.records.length ? <RecordList records={a.records} /> : <p>{t("relations.unknown")}</p>}
        </section>
      ))}
    </div>
  );
}

/** Alarms in time order, each opening its page. */
function AlarmList({ alarms }: { alarms: Row[] }) {
  return (
    <ul className="relations-alarms">
      {[...alarms].sort((a, b) => Date.parse(a.first_event_at) - Date.parse(b.first_event_at)).map((a) => (
        <li key={a.id}><SeverityLabel severity={a.severity} /><Link className="mono" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link>
          <Link className="name" to={`/alarms/${a.id}`} title={a.title}>{a.title}</Link><span className="muted">{formatShort(a.first_event_at)}</span></li>
      ))}
    </ul>
  );
}
