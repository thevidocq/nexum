import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { Alarm, Severity } from "../../api/types";
import { SeverityLabel } from "../../components/AlarmBits";
import { CitedText } from "../../components/Citations";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { standingRun } from "../alarms/investigation/steps";
import { useInvestigations } from "../alarms/useInvestigation";
import { analysisIn, analysisText, isAnalysed } from "../cases/analysed";
import type { CaseDetail } from "../cases/api";
import { useShortCaseName } from "../cases/name";
import { EntityPreview } from "./EntityPreview";
import { type GraphNode, kindOf, type NodeKind, shortLabel } from "./graph";

/** What the selected node is, under the graph. `cases`: those whose alarms are shown, the page's own first. */
export function Preview({ cases, node }: { cases: CaseDetail[]; node: GraphNode }) {
  if (node.kind === "case") return <CasePreview id={node.ref!} />;
  if (node.kind !== "alarm") return <EntityPreview cases={cases} node={node} />;
  return <AlarmPreview node={node} kase={cases.find((c) => c.alarms.some((a) => a.id === node.ref))} />;
}

/** `kase`: its case, whose investigation may have assessed it with another alarm. `withCase`: the case it is in is told. */
export function AlarmPreview({ node, kase, withCase }: { node: GraphNode; kase?: CaseDetail; withCase?: boolean }) {
  const { t } = useTranslation();
  const id = node.ref!;
  const q = useQuery({ queryKey: ["alarm", id], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${id}`) });
  const inv = useInvestigations(id);
  const ofCase = useInvestigations(kase?.alarms[0].id ?? "", !!kase, undefined, kase?.id ?? "none");
  const a = q.data;
  const verdict = standingRun(inv.list.data ?? [])?.result?.verdict;
  const own = { id, ref: a?.external_ref ?? null, investigation: a?.investigation ?? null };
  const withRef = isAnalysed(own) ? undefined : analysisIn(own, standingRun(ofCase.list.data ?? [])?.analyses ?? [], false).withRef;
  const of = (kind: NodeKind) => [...new Set(a?.entities.filter((e) => kindOf(e.type) === kind).map((e) => shortLabel(kind, e.value)))].join(", ");
  return (
    <Card to={`/alarms/${id}`} open={t("relations.open_alarm")} title={a?.title ?? node.note ?? node.label} severity={node.severity!} refText={own.ref}
      text={verdict?.summary || a?.description} waits={q.isLoading || inv.list.isLoading} error={q.error ?? inv.list.error}>
      <Fact label={t("relations.verdict")}>{a && (withRef ? t("investigation.case_with", { ref: withRef }) : analysisText(own, t))}</Fact>
      <Fact label={t("relations.date")}>{a && formatDateTime(a.first_event_at ?? a.source_created_at ?? a.created_at)}</Fact>
      <Fact label={t("entity.account")}>{of("account")}</Fact>
      <Fact label={t("entity.host")}>{of("host")}</Fact>
      {withCase && a?.case && <Fact label={t("investigation.kv_case")}><Link className="mono" to={`/cases/${a.case.id}`}>{a.case.ref}</Link></Fact>}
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
    <Card to={`/cases/${id}`} open={t("relations.open_case")} title={name(k)} severity={k.severity} refText={k.ref}
      text={standingRun(inv.list.data ?? [])?.result?.verdict?.summary} waits={inv.list.isLoading} error={inv.list.error}>
      <Fact label={t("relations.verdict")}>{analysisText(k, t)}</Fact>
      <Fact label={t("relations.date")}>{formatDateTime(k.first_event_at)}</Fact>
      <Fact label={t("relations.alarms")}>{k.alarm_count}</Fact>
      <Fact label={t("alarm.state")}>{t(`state.${k.state}`)}</Fact>
    </Card>
  );
}

/** In short, what it is: the rest is on its page. */
function Card({ to, open, title, severity, refText, text, waits, error, children }: {
  to: string; open: string; title: string; severity: Severity; refText: string | null; text?: string | null; waits: boolean; error: Error | null; children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <section className="panel relations-preview">
      <div className="relations-head"><SeverityLabel severity={severity} />{refText && <span className="mono muted">{refText}</span>}<Link className="analysis-link" to={to}>{open}</Link></div>
      <h2>{title}</h2>
      <ErrorAlert error={error} />
      <p className={text ? undefined : "muted"}>{text ? <CitedText text={text} /> : waits ? t("common.loading") : t("relations.no_summary")}</p>
      <dl className="relations-facts">{children}</dl>
    </section>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd>{children || "—"}</dd></div>;
}
