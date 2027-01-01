import { useQuery } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, isPassing } from "../../../api/client";
import type { Alarm, Investigation } from "../../../api/types";
import { CitationsProvider, citationsOf } from "../../../components/Citations";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import { formatDateTime, formatNumber } from "../../../i18n";
import type { CaseDetail } from "../../cases/api";
import { currentAnalysis, investigated, waitsForAlarms } from "../investigation/CaseAnalyses";
import { investigationNumber, isBusy, runsOf, standingRun } from "../investigation/steps";
import { activityText } from "../RunActivity";
import { useInvestigations } from "../useInvestigation";
import { CaseAnalysisPicker } from "./CaseAnalysisPicker";
import { ExchangeDetail } from "./ExchangeDetail";
import { Lanes } from "./Lanes";
import { LiveMap } from "./LiveMap";
import { Log } from "./Log";
import { PartyList } from "./PartyList";
import { activeAt, begunAt, clock, currentAt, partyOf, timeline, tokensAt, type Party, type Trace } from "./trace";
import { useMoment } from "./useMoment";
import { useNames } from "./useNames";

/** An investigation from the inside: who the agent talks to, what each says, where the time and the tokens go. Live while
 *  it runs, whole once it is over. Opened from the alarm or the case, where it goes back to. */
export function AnalysisPage() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const caseId = params.get("case");
  const alarm = useQuery({ queryKey: ["alarm", id], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${id}`) });
  const kase = useQuery({ queryKey: ["case", caseId], enabled: !!caseId, queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${caseId}`) });
  const inv = useInvestigations(id, true, undefined, caseId ?? undefined);
  const [chosen, choose] = useState<string>();
  const runs = inv.list.data ?? [];
  const run = runs.find((r) => r.id === params.get("run")) ?? standingRun(runs);
  const error = alarm.error ?? inv.list.error ?? kase.error;
  if (error && !(alarm.data && inv.list.data && isPassing(error))) return <ErrorAlert error={error} />;
  if (!alarm.data || !inv.list.data) return <div className="muted">{t("common.loading")}</div>;
  // Back to where the link is: the band while the investigation runs, else the Investigation tab.
  const back = `${caseId ? `/cases/${caseId}` : `/alarms/${id}`}${run && !isBusy(run) ? "?tab=investigation" : ""}`;
  const ref = caseId ? kase.data?.ref ?? "" : alarm.data.external_ref ?? alarm.data.title;
  // A case's verdict comes after the investigations of its alarms: all of them are here, and the one going on is shown.
  const parts = investigated(run?.analyses ?? []);
  const several = parts.length > 0 || (kase.data?.alarms.filter((a) => !a.duplicate_of).length ?? 0) > 1;
  const others = runs.filter((r) => !parts.some((a) => !a.kept && a.run_id === r.id)); // the alarm's own analysis is in the list
  const all = run && several ? [...parts, { ...run, run_id: run.id, alarm_id: run.alarm_id, ref: alarm.data.external_ref, title: alarm.data.title,
    outcome: run.result?.verdict?.outcome ?? null, confidence: run.result?.verdict?.confidence ?? null }] : [];
  const shown = all.find((a) => a.run_id === chosen) ?? all.find((a) => run && a.run_id === currentAnalysis(run));
  return (
    <div className="analysis">
      <div className="analysis-head">
        <div className="analysis-title">
          <div className="crumb">{caseId ? t("cases.title") : t("alarms.title")} / <Link className="mono" to={back}>{ref}</Link> / {t("analysis.crumb")}</div>
          <h1>{t("analysis.title", { ref })}</h1>
          <div className="muted">{!several && `${alarm.data.title} · `}{alarm.data.organization.name}</div>
        </div>
        {others.length > 1 && run && (
          <select className="input analysis-run" aria-label={t("analysis.run")} value={run.id}
            onChange={(e) => setParams((p) => { p.set("run", e.target.value); return p; }, { replace: true })}>
            {others.map((r) => <option key={r.id} value={r.id}>{runName(t, runs, r)}</option>)}
          </select>
        )}
        <Link className="btn analysis-back" to={back}><Icon name="arrow-left" size={15} /> {t(caseId ? "analysis.back_case" : "analysis.back")}</Link>
      </div>
      <ErrorAlert error={error} />
      {run && several && kase.data && <CaseAnalysisPicker kase={kase.data} analyses={run.analyses ?? []} busy={isBusy(run)} own={all.at(-1)!} chosen={shown!.run_id} onChoose={choose} />}
      {!run ? <div className="empty">{t(caseId ? "investigation.none_case" : "investigation.none")}</div>
        : <AlarmAnalysis key={shown?.run_id ?? run.id} alarmId={shown?.alarm_id ?? run.alarm_id} runId={shown?.run_id ?? run.id}
          alarms={caseId && (shown?.run_id ?? run.id) === run.id ? kase.data?.alarms.filter((a) => !a.duplicate_of).length : undefined} />}
    </div>
  );
}

/** A run in the selector: the number of its investigation, as in the Investigation tab, and when it began. */
function runName(t: TFunction, runs: Investigation[], run: Investigation): string {
  const n = investigationNumber(runs, run.investigation_id) ?? 1;
  return t(run.id === run.investigation_id ? "analysis.run_of" : "analysis.follow_up_of", { n, when: formatDateTime(run.created_at) });
}

/** One run of an alarm: the page's own, or that of another alarm of its case. `alarms`: how many the case's own run assesses. */
function AlarmAnalysis({ alarmId, runId, alarms }: { alarmId: string; runId: string; alarms?: number }) {
  const { t } = useTranslation();
  const alarm = useQuery({ queryKey: ["alarm", alarmId], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${alarmId}`) });
  const inv = useInvestigations(alarmId);
  const runs = inv.list.data ?? [];
  const run = runs.find((r) => r.id === runId);
  const error = alarm.error ?? inv.list.error;
  if (error && !(alarm.data && run && isPassing(error))) return <ErrorAlert error={error} />;
  if (!alarm.data || !inv.list.data) return <div className="muted">{t("common.loading")}</div>;
  if (!run) return <div className="empty">{t("investigation.none")}</div>;
  return (
    <CitationsProvider citations={citationsOf(runsOf(runs, run.investigation_id))}>
      <RunAnalysis alarmId={alarmId} run={run} inv={inv} alarmRef={alarm.data.external_ref ?? ""} alarms={alarms}
        source={t(`connector_types.${alarm.data.source_type}`, { defaultValue: alarm.data.connector.name })} />
    </CitationsProvider>
  );
}

function RunAnalysis({ alarmId, run, inv, source, alarmRef, alarms = 1 }: {
  alarmId: string; run: Investigation; inv: ReturnType<typeof useInvestigations>; source: string; alarmRef: string; alarms?: number;
}) {
  const { t } = useTranslation();
  const running = isBusy(run);
  const q = useQuery({ queryKey: ["trace", alarmId, run.id], queryFn: async () => {
    const trace = await api.get<Trace>(`/api/v1/alarms/${alarmId}/investigations/${run.id}/trace`);
    return { trace, skew: Date.parse(trace.now) - Date.now() };
  }, refetchInterval: running ? 1500 : false });
  // The run ended: read once more, whole.
  const was = useRef(running);
  useEffect(() => { if (was.current && !running) void q.refetch(); was.current = running; }, [running]); // eslint-disable-line react-hooks/exhaustive-deps
  const [log, setLog] = useState(false);
  const [chosen, choose] = useState<number>();
  const [party, setParty] = useState<Party>(); // its exchanges are listed, instead of one in full
  const setChosen = (id?: number) => { setParty(undefined); choose(id); };
  const names = useNames(run, source, q.data?.trace.integrations ?? []);
  const { exchanges, start } = q.data ? timeline(q.data.trace) : { exchanges: [], start: 0 };
  const end = Math.max(1, q.data?.trace.finished_at ? Date.parse(q.data.trace.finished_at) - start : 0, ...exchanges.map((e) => e.to ?? 0));
  const at = useMoment(running, () => Math.max(0, Date.now() + (q.data?.skew ?? 0) - start), end);
  if (q.error && !(q.data && isPassing(q.error))) return <ErrorAlert error={q.error} />;
  if (!q.data) return <div className="muted">{t("common.loading")}</div>;
  if (run.status === "queued") return <div className="empty">{waitsForAlarms(run) ? t("investigation.starts_after_alarms") : activityText(run, t)}</div>;
  if (exchanges.length === 0) return <div className="empty">{t("analysis.empty")}</div>;

  const begun = begunAt(exchanges, at);
  const shown = begun.find((e) => e.id === chosen) ?? currentAt(exchanges, at);
  const has = (p: Party) => exchanges.some((e) => e.party === p);
  // Whom the agent asks: the source, Mentis, the other alarms and each integration in use always have their place while it runs.
  const reachable = q.data.trace.integrations;
  const sides = [...(["source", "knowledge", "related"] as Party[]), ...reachable.map((i) => partyOf(i.name))].filter((p) => has(p) || running);
  const lanes = (["model", ...sides, "check", "nexum"] as Party[]).filter((p) => p === "model" || has(p) || running);
  const active = activeAt(exchanges, at);
  const last = active.at(-1);
  // What the agent does: its own work, or whom it waits for.
  const mine = active.filter((e) => ["model", "alarm", "nexum"].includes(e.party)).at(-1);
  const doing = mine ? names.title(mine) : last && t("analysis.waits_for", { who: names.party[last.party] });
  const notes: Partial<Record<Party, string>> = { alarm: alarms > 1 ? "" : alarmRef, model: exchanges.find((e) => e.party === "model" || e.party === "alarm")?.model ?? run.model ?? "",
    check: exchanges.find((e) => e.party === "check")?.model ?? t("analysis.note_check"), source: t("analysis.note_source"), knowledge: t("analysis.note_knowledge"),
    related: t("analysis.note_related"), ...Object.fromEntries(reachable.map((i) => [partyOf(i.name), // two of one product: told apart by their names
      reachable.some((x) => x !== i && x.product === i.product) ? i.name : t(`integrations.type_${i.type}`, { defaultValue: i.type })])) };
  const own = begun.filter((e) => e.party === party);
  const pick = (p: Party) => {
    const of = begun.filter((e) => e.party === p);
    setChosen(of.at(-1)?.id);
    if (of.length > 1) setParty(p);
  };
  // How it ended: an analyst who stopped it is no failure.
  const ended = run.status !== "failed" ? "analysis.over" : run.error_code === "stopped" ? "investigation.out_stopped" : "analysis.failed";
  // A live axis leaves room ahead, so the blocks do not shrink at every tick.
  const total = running ? Math.max(120_000, Math.ceil((at * 1.15) / 60_000) * 60_000) : end;
  const tokens = tokensAt(exchanges, at);
  return (
    <>
      <div className="analysis-bar">
        {running ? <span className="analysis-state on"><i aria-hidden="true" />{t("analysis.live")}</span>
          : <span className={`analysis-state${run.status === "failed" ? " danger-text" : ""}`}>{t(ended)}</span>}
        <dl className="analysis-kpi">
          <div><dd>{clock(at)}</dd><dt>{t("analysis.kpi_time")}</dt></div>
          <div><dd>{begun.filter((e) => e.party === "source").length}</dd><dt>{t("analysis.kpi_queries")}</dt></div>
          <div><dd>{tokens >= 1000 ? `${formatNumber(tokens / 1000, 0)}k` : tokens}</dd><dt>{t("analysis.kpi_tokens")}</dt></div>
        </dl>
        <div className="segmented">
          <button type="button" aria-pressed={!log} onClick={() => setLog(false)}>{t("analysis.view_map")}</button>
          <button type="button" aria-pressed={log} onClick={() => setLog(true)}>{t("analysis.view_log")}</button>
        </div>
      </div>
      {log ? <section className="panel analysis-main"><Log run={run} exchanges={exchanges} t={at} names={names.party} title={names.title} selected={shown?.id} onSelect={setChosen} /></section>
        : <>
          <section className="panel analysis-main">
            <LiveMap exchanges={exchanges} t={at} sides={sides}
              names={alarms > 1 ? { ...names.party, alarm: t("analysis.party_alarms", { count: alarms }) } : names.party} notes={notes} alarms={alarms} onPick={pick} picked={party}
              current={doing ?? t(running ? "analysis.thinks" : ended)} />
          </section>
          <section className="panel"><Lanes exchanges={exchanges} t={at} total={total} parties={lanes} names={names.party} title={names.title}
            selected={party ? undefined : shown?.id} onSelect={setChosen} /></section>
        </>}
      {shown && (
        <section className="panel analysis-detail">
          {chosen !== undefined && begun.some((e) => e.id === chosen) && running &&
            <button type="button" className="link-btn analysis-follow" onClick={() => setChosen(undefined)}>{t("analysis.follow")}</button>}
          {party && !log ? <PartyList key={party} run={run} party={party} own={own} exchanges={exchanges} t={at} inv={inv} source={source}
            names={names.party} title={names.title} onSelect={setChosen} />
            : <ExchangeDetail run={run} e={shown} exchanges={exchanges} t={at} inv={inv} source={source} names={names.party} title={names.title} onSelect={setChosen} />}
        </section>
      )}
    </>
  );
}
