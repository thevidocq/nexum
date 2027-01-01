import { useQuery } from "@tanstack/react-query";
import { Children, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../../api/client";
import type { Alarm, Severity, Verdict } from "../../../api/types";
import { SeverityLabel } from "../../../components/AlarmBits";
import { CitedText } from "../../../components/Citations";
import { ErrorAlert } from "../../../components/Feedback";
import { formatDateTime } from "../../../i18n";
import { standingRun } from "../../alarms/investigation/steps";
import { useInvestigations } from "../../alarms/useInvestigation";
import { analysisIn, analysisText, isAnalysed } from "../analysed";
import { type CaseAlarm, type CaseDetail, tacticLabel } from "../api";
import { formatSpan, formatWindow, useShortCaseName } from "../name";
import { AlarmList, EntityPreview } from "./EntityPreview";
import { type GraphNode, kindOf, type NodeKind, shortLabel } from "./graph";

/** What the selected node is, under the graph. `cases`: those whose alarms are shown, the page's own first. */
export function Preview({ cases, node }: { cases: CaseDetail[]; node: GraphNode }) {
  if (node.kind === "case") return <CasePreview id={node.ref!} />;
  if (node.kind !== "alarm") return <EntityPreview cases={cases} node={node} />;
  const of = cases.find((c) => c.alarms.some((a) => a.id === node.ref))!;
  return <AlarmPreview kase={of} alarm={of.alarms.find((a) => a.id === node.ref)!} linked={of !== cases[0]} />;
}

/** `linked`: an alarm of another case than the page's. */
function AlarmPreview({ kase, alarm: a, linked }: { kase: CaseDetail; alarm: CaseAlarm; linked: boolean }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["alarm", a.id], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${a.id}`) });
  const inv = useInvestigations(a.id);
  const ofCase = useInvestigations(kase.alarms[0].id, true, undefined, kase.id);
  const verdict = standingRun(inv.list.data ?? [])?.result?.verdict;
  const withRef = isAnalysed(a) ? undefined : analysisIn(a, standingRun(ofCase.list.data ?? [])?.analyses ?? [], false).withRef;
  const d = q.data;
  return (
    <Card to={`/alarms/${a.id}`} open={t("relations.open_alarm")} title={a.title} severity={a.severity} refText={a.ref}
      verdict={verdict} text={d?.description} waits={q.isLoading || inv.list.isLoading} error={q.error ?? inv.list.error}>
      <Fact label={t("relations.verdict")}>{withRef ? t("investigation.case_with", { ref: withRef }) : analysisText(a, t)}</Fact>
      <VerdictFacts verdict={verdict} severity={a.severity} />
      <Fact label={t("relations.date")}>{formatDateTime(a.first_event_at)}</Fact>
      <Fact label={t("alarm.state")}>{t(`state.${a.state}`)}</Fact>
      <Fact label={t("alarm.owner")}>{d && (d.owner?.name ?? t("alarm.unassigned"))}</Fact>
      <Fact label={t("investigation.kv_case")}>{linked && <Link className="mono" to={`/cases/${kase.id}`}>{kase.ref}</Link>}</Fact>
      <Fact label={t("alarm.rule")}>{a.rule_name !== a.title && a.rule_name}</Fact>
      <Fact label={t("alarm.products")}>{a.products.join(", ")}</Fact>
      <Fact label={t("alarm.mitre_tactics")}>{a.mitre_tactics.map(tacticLabel).join(", ")}</Fact>
      <Fact label={t("alarm.mitre_techniques")}>{d?.mitre_techniques.join(", ")}</Fact>
      <EntityFacts kase={kase} alarm={a.id} />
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
  const verdict = standingRun(inv.list.data ?? [])?.result?.verdict;
  const alarms = k.alarms.filter((a) => !a.duplicate_of);
  return (
    <Card to={`/cases/${id}`} open={t("relations.open_case")} title={name(k)} severity={k.severity} refText={k.ref}
      verdict={verdict} waits={inv.list.isLoading} error={inv.list.error}
      after={<><h3 className="pgroup-h">{t("relations.alarms")}<span>{alarms.length}</span></h3><AlarmList alarms={alarms} /></>}>
      <Fact label={t("relations.verdict")}>{analysisText(k, t)}</Fact>
      <VerdictFacts verdict={verdict} severity={k.severity} />
      <Fact label={t("cases.window")}>{formatWindow(k.first_event_at, k.last_event_at)} · {formatSpan(k.first_event_at, k.last_event_at)}</Fact>
      <Fact label={t("alarm.state")}>{t(`state.${k.state}`)}</Fact>
      <Fact label={t("alarm.owner")}>{k.owner?.name ?? t("alarm.unassigned")}</Fact>
      <Fact label={t("alarm.products")}>{k.products.join(", ")}</Fact>
      <Fact label={t("alarm.mitre_tactics")}>{k.tactics.map(tacticLabel).join(" → ")}</Fact>
      <EntityFacts kase={k} />
    </Card>
  );
}

/** The category and the severity of the verdict, this one when it changes that of the alarm. */
function VerdictFacts({ verdict: v, severity }: { verdict?: Verdict; severity: Severity }) {
  const { t } = useTranslation();
  return (
    <>
      <Fact label={t("investigation.kv_category")}>{v?.category && t(`category.${v.category}`)}</Fact>
      <Fact label={t("relations.verdict_severity")}>{v?.severity && v.severity.to !== severity && t(`severity.${v.severity.to}`)}</Fact>
    </>
  );
}

/** The entities of the case, or of one of its alarms, by kind. */
function EntityFacts({ kase, alarm }: { kase: CaseDetail; alarm?: string }) {
  const { t } = useTranslation();
  const of = (kind: NodeKind) => [...new Set(kase.entities.filter((e) => kindOf(e.type) === kind && (!alarm || e.alarms.includes(alarm)))
    .map((e) => shortLabel(kind, e.value)))].join(", ");
  return (
    <>
      <Fact label={t("entity.account")}>{of("account")}</Fact>
      <Fact label={t("entity.host")}>{of("host")}</Fact>
      <Fact label={t("relations.indicators")}>{of("indicator")}</Fact>
      <Fact label={t("relations.other_entities")}>{of("other")}</Fact>
    </>
  );
}

/** The summary of the verdict (else `text`), the facts, what the investigation found and the actions it recommends. */
function Card({ to, open, title, severity, refText, verdict: v, text, waits, error, children, after }: {
  to: string; open: string; title: string; severity: Severity; refText: string | null; verdict?: Verdict; text?: string | null;
  waits: boolean; error: Error | null; children: ReactNode; after?: ReactNode;
}) {
  const { t } = useTranslation();
  const summary = v?.summary || text;
  const actions = typeof v?.recommendations === "string" ? [v.recommendations] : v?.recommendations ?? [];
  return (
    <section className="panel relations-preview">
      <div className="relations-head"><SeverityLabel severity={severity} />{refText && <span className="mono muted">{refText}</span>}<Link className="analysis-link" to={to}>{open}</Link></div>
      <h2>{title}</h2>
      <ErrorAlert error={error} />
      <p className={summary ? undefined : "muted"}>{summary ? <CitedText text={summary} /> : waits ? t("common.loading") : t("relations.no_summary")}</p>
      <dl className="relations-facts">{children}</dl>
      <Points title={t("relations.evidence")} items={v?.evidence?.map((e) => e.finding) ?? []} />
      <Points title={t("relations.actions")} items={actions} />
      {after}
    </section>
  );
}

function Points({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return <><h3 className="pgroup-h">{title}</h3><ul className="relations-points">{items.map((x, i) => <li key={i}><CitedText text={x} /></li>)}</ul></>;
}

/** Left out when it is not known. */
function Fact({ label, children }: { label: string; children: ReactNode }) {
  return Children.toArray(children).some((x) => x !== "") ? <div><dt>{label}</dt><dd>{children}</dd></div> : null;
}
