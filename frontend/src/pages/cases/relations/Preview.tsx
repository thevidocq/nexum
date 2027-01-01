import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../../api/client";
import type { Alarm } from "../../../api/types";
import { SeverityLabel } from "../../../components/AlarmBits";
import { ErrorAlert } from "../../../components/Feedback";
import { formatDateTime } from "../../../i18n";
import { standingRun } from "../../alarms/investigation/steps";
import { useInvestigations } from "../../alarms/useInvestigation";
import { analysisIn, analysisText, isAnalysed } from "../analysed";
import type { CaseAlarm, CaseDetail } from "../api";
import { formatShort, useShortCaseName } from "../name";
import { type GraphNode, kindOf, shortLabel } from "./graph";

/** What the selected node is, under the graph: an alarm or a linked case with its summary, an entity with its alarms. */
export function Preview({ kase, node }: { kase: CaseDetail; node: GraphNode }) {
  if (node.kind === "case") return <CasePreview id={node.ref!} />;
  if (node.kind === "alarm") return <AlarmPreview kase={kase} alarm={kase.alarms.find((a) => a.id === node.ref)!} />;
  return <EntityPreview kase={kase} node={node} />;
}

function AlarmPreview({ kase, alarm: a }: { kase: CaseDetail; alarm: CaseAlarm }) {
  const { t } = useTranslation();
  const alarm = useQuery({ queryKey: ["alarm", a.id], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${a.id}`) });
  const inv = useInvestigations(a.id);
  const ofCase = useInvestigations(kase.alarms[0].id, true, undefined, kase.id);
  const verdict = standingRun(inv.list.data ?? [])?.result?.verdict;
  const withRef = isAnalysed(a) ? undefined : analysisIn(a, standingRun(ofCase.list.data ?? [])?.analyses ?? [], false).withRef;
  const of = (kind: string) => kase.entities.filter((e) => kindOf(e.type) === kind && e.alarms.includes(a.id)).map((e) => shortLabel(kindOf(e.type), e.value)).join(", ");
  return (
    <Card to={`/alarms/${a.id}`} open={t("relations.open_alarm")} title={a.title} head={<><SeverityLabel severity={a.severity} />{a.ref && <span className="mono muted">{a.ref}</span>}</>}
      text={verdict?.summary || alarm.data?.description} waits={alarm.isLoading || inv.list.isLoading} error={alarm.error ?? inv.list.error}>
      <Fact label={t("relations.verdict")}>{withRef ? t("investigation.case_with", { ref: withRef }) : analysisText(a, t)}</Fact>
      <Fact label={t("relations.date")}>{formatDateTime(a.first_event_at)}</Fact>
      <Fact label={t("entity.account")}>{of("account")}</Fact>
      <Fact label={t("entity.host")}>{of("host")}</Fact>
    </Card>
  );
}

function CasePreview({ id }: { id: string }) {
  const { t } = useTranslation();
  const name = useShortCaseName();
  const q = useQuery({ queryKey: ["case", id], queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${id}`) });
  const inv = useInvestigations(q.data?.alarms[0]?.id ?? "", !!q.data, undefined, id);
  if (!q.data) return <section className="panel relations-preview">{q.error ? <ErrorAlert error={q.error} /> : <span className="muted">{t("common.loading")}</span>}</section>;
  const k = q.data;
  return (
    <Card to={`/cases/${id}`} open={t("relations.open_case")} title={name(k)} head={<><SeverityLabel severity={k.severity} /><span className="mono muted">{k.ref}</span></>}
      text={standingRun(inv.list.data ?? [])?.result?.verdict?.summary} waits={inv.list.isLoading} error={inv.list.error}>
      <Fact label={t("relations.verdict")}>{analysisText(k, t)}</Fact>
      <Fact label={t("relations.date")}>{formatDateTime(k.first_event_at)}</Fact>
      <Fact label={t("relations.alarms")}>{k.alarm_count}</Fact>
      <Fact label={t("relations.state")}>{t(`state.${k.state}`)}</Fact>
    </Card>
  );
}

function EntityPreview({ kase, node }: { kase: CaseDetail; node: GraphNode }) {
  const { t } = useTranslation();
  return (
    <section className="panel relations-preview">
      <div className="relations-head"><span className="muted">{t(`entity.${node.type}`, { defaultValue: node.type })}</span></div>
      <h2>{node.value}</h2>
      <AlarmsOf kase={kase} node={node} />
    </section>
  );
}

/** The alarms an entity is in, in time order. */
export function AlarmsOf({ kase, node }: { kase: CaseDetail; node: GraphNode }) {
  const ids = new Set(kase.entities.find((e) => e.type === node.type && e.value === node.value)?.alarms);
  const alarms = kase.alarms.filter((a) => ids.has(a.id)).sort((a, b) => Date.parse(a.first_event_at) - Date.parse(b.first_event_at));
  return (
    <ul className="relations-alarms">
      {alarms.map((a) => (
        <li key={a.id}><SeverityLabel severity={a.severity} /><Link className="mono" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link>
          <Link className="name" to={`/alarms/${a.id}`} title={a.title}>{a.title}</Link><span className="muted">{formatShort(a.first_event_at)}</span></li>
      ))}
    </ul>
  );
}

function Card({ to, open, title, head, text, waits, error, children }: {
  to: string; open: string; title: string; head: ReactNode; text?: string | null; waits: boolean; error: Error | null; children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <section className="panel relations-preview">
      <div className="relations-head">{head}<Link className="analysis-link" to={to}>{open}</Link></div>
      <h2>{title}</h2>
      <ErrorAlert error={error} />
      <p className={text ? undefined : "muted"}>{text || (waits ? t("common.loading") : t("relations.no_summary"))}</p>
      <dl className="relations-facts">{children}</dl>
    </section>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd>{children || "—"}</dd></div>;
}
