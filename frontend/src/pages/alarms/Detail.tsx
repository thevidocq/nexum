import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, isPassing } from "../../api/client";
import type { Alarm, AlarmState } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { useListAddress } from "../../components/listAddress";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Menu, type MenuItem } from "../../components/Menu";
import { formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AssignDialog, CloseDialog, NoteDialog } from "./Dialogs";
import { InvestigationBand } from "./investigation/InvestigationBand";
import { InvestigationTab } from "./investigation/InvestigationTab";
import { SeriesBand } from "./investigation/SeriesBand";
import { isBusy, standingRun } from "./investigation/steps";
import { JournalTab } from "./JournalTab";
import { caseGoing, useStartAlarm } from "./investigation/useStartAlarm";
import { useInvestigations } from "./useInvestigation";
import { AlarmProperties } from "./AlarmProperties";
import { Overview } from "./Overview";
import { AttackGraphTab } from "./investigation/AttackGraphTab";
import { RawPanel } from "./RawPanel";
import { LinkedCases } from "../cases/LinkedCases";
import { CaseOverview } from "../cases/CaseOverview";
import { shortName, useCaseName } from "../cases/name";
import type { CaseDetail } from "../cases/api";
import { staleCase } from "../cases/staleCase";

// Three tabs, each thing in one place: the overview (the alarm, the assessment, the original event); with AI use, the
// investigation (how the AI reached its verdict: classification, screening, the case's chain); the timeline (the
// analyses, what analysts write and what the system records). The verdict is in the band above the tabs.
type Tab = "overview" | "investigation" | "attack_graph" | "timeline";
const TABS: Tab[] = ["overview", "investigation", "attack_graph", "timeline"];
const AI_TABS: Tab[] = ["investigation", "attack_graph"];
// Links written before name the old tabs.
const LEGACY: Record<string, Tab> = { verdict: "investigation", screening: "investigation", journal: "timeline", activity: "timeline", raw: "overview" };

function initialTab(param: string | null, withAi: boolean): Tab {
  const tab = (param && (LEGACY[param] ?? param)) as Tab | null;
  return tab && TABS.includes(tab) && (withAi || !AI_TABS.includes(tab)) ? tab : "overview";
}
const NEXT: Partial<Record<AlarmState, AlarmState[]>> = {
  acknowledged: ["waiting_organization", "escalated"],
  waiting_organization: ["acknowledged", "escalated"],
  escalated: ["acknowledged", "waiting_organization"],
};

/** The alarm page. Keyed by the alarm id: opening another alarm (a related one) starts from a clean page, so no tab,
 *  dialog, AI draft or form of the previous alarm carries over. */
export function AlarmDetail() {
  const { id = "" } = useParams();
  return <AlarmPage key={id} id={id} />;
}

/** The alarm page; with `kase`, the page of that case: its verdict, state and owner, its name and figures in the
 *  header, the chain and the entities of all its alarms in the overview; `id` is the alarm its verdict is about. `caseError`: the case could not be read again. */
export function AlarmPage({ id, kase, caseError }: { id: string; kase?: CaseDetail; caseError?: unknown }) {
  const { t } = useTranslation();
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [params] = useSearchParams();
  const withAi = can("ai.use");
  const [tab, setTab] = useState<Tab>(() => initialTab(params.get("tab"), withAi));
  const [focus, setFocus] = useState<{ seq: number; at: number }>();
  const inv = useInvestigations(id, withAi, () => setTab("investigation"), kase?.id);
  // On the page of an alarm of a case, its own investigation; the case's only when it has none, to read, not to decide.
  const all = inv.list.data ?? [];
  const own = all.filter((r) => !r.case_id && r.review_state !== "superseded");
  const runs = kase || own.length === 0 ? all : own;
  // The original event, in a panel on the right.
  const [raw, setRaw] = useState(false);
  const closeRaw = useCallback(() => setRaw(false), []);
  const [dialog, setDialogState] = useState<"close" | "assign" | "reopen" | AlarmState | null>(null);
  const q = useQuery({ queryKey: ["alarm", id], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${id}`), refetchInterval: 30_000,
    placeholderData: kase ? keepPreviousData : undefined });  // the verdict of the case moved to another alarm: the page stays
  // Of a case, the state and the owner are its own.
  const a = q.data && kase ? { ...q.data, state: kase.state, outcome: kase.outcome as Alarm["outcome"], owner: kase.owner } : q.data;
  const caseName = useCaseName();
  const listAddress = useListAddress();
  // On the alarm's own page, the case it is in: its verdict names it and says which incidents the approval updates.
  const caseQuery = useQuery({ queryKey: ["case", a?.case?.id], enabled: !kase && withAi && !!a?.case,
    queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${a!.case!.id}`), refetchInterval: 30_000 });
  const inCase = caseQuery.data;
  const starting = useStartAlarm(inv, !kase && a?.case ? inCase : undefined);

  const refresh = (updated?: Alarm) => {
    if (updated) qc.setQueryData(["alarm", id], updated);
    void qc.invalidateQueries({ queryKey: ["alarm", id] });
    void qc.invalidateQueries({ queryKey: ["journal", id] });
    void qc.invalidateQueries({ queryKey: ["alarms"] });
    void qc.invalidateQueries({ queryKey: ["alarm-counts"] });
    const caseId = kase?.id ?? a?.case?.id;
    if (caseId) {
      void qc.invalidateQueries({ queryKey: ["case", caseId] });
      void qc.invalidateQueries({ queryKey: ["cases"] });
      void qc.invalidateQueries({ queryKey: ["case-counts"] });
    }
  };
  const act = useMutation({
    // On the page of a case they are actions on the case: all its open alarms, or none. An alarm is reopened on its own.
    mutationFn: async ({ path, body }: { path: string; body?: object }): Promise<Alarm | undefined> => {
      if (!kase || path === "reopen" || path === "separate") return api.post<Alarm>(`/api/v1/alarms/${id}/${path}`, body);
      const changed = await api.post<CaseDetail>(`/api/v1/cases/${kase.id}/actions`, { ...body, action: path, version: kase.version });
      qc.setQueryData(["case", kase.id], changed);
      return undefined;
    },
    onSuccess: (updated) => { refresh(updated); setDialogState(null); },
    // In a dialog the error shows there; otherwise as a notice.
    onError: (e) => { if (!dialog) toast.error(e); if (kase) staleCase(qc, e, kase.id); refresh(); },
  });
  // Opening or closing a dialog clears the last action's error (it belongs to the dialog it was shown in).
  const setDialog = (d: typeof dialog) => { act.reset(); setDialogState(d); };

  // A refresh that failed for now leaves the page, with what is being written in it (a closing note, a comment).
  if (q.error && !(a && isPassing(q.error))) return <ErrorAlert error={q.error} />;
  if (!a) return <div className="muted">{t("common.loading")}</div>;

  const mine = a.owner?.id === me?.id;
  const lead = can("alarm.assign_any");
  const open = a.state !== "closed";
  const canAct = can("alarm.handle") && (mine || lead);
  const next = NEXT[a.state] ?? [];
  // An occurrence of a series follows the investigation of the series' first alarm: it has none of its own.
  const occurrence = !!a.duplicate && !kase;

  // Compact, on the title's line: the AI, *More*, then one primary action (take, close or reopen). *More* holds
  // the rest in groups: the state changes, the assignment, the investigation, the series.
  // An open occurrence is handled with its series (the server refuses the rest): only *Not part of the series*.
  const handled = open && !occurrence;
  const canTake = handled && !a.owner && can("alarm.handle");
  const canClose = handled && can("alarm.close") && (!a.owner || mine || lead);
  // A verdict to decide closes the alarm or the case with its approval: closing by hand is in *More*, not a second main button.
  const deciding = withAi && !!standingRun(runs)?.result?.verdict && (!!kase || !standingRun(runs)?.case_id)
    && ["awaiting", "needs_analyst"].includes(standingRun(runs)?.review_state ?? "");
  const transitions = handled && canAct ? next : [];
  // Start again from *More* once the latest investigation has a verdict (while it runs, the band has Stop; when it
  // failed or never ran, the band has the action).
  const canRestart = withAi && !occurrence && can("alarm.handle") && open && !isBusy(runs[0])
    && !(!kase && a.case && caseGoing(inCase))
    && standingRun(runs)?.status === "succeeded";
  // A case of several alarms: only its verdict, from what is known of the others, or every alarm from the beginning.
  const several = (kase?.alarms.filter((x) => !x.duplicate_of).length ?? 0) > 1;
  const gState = t("alarm.state"), gOwner = t("alarm.assignment"), gAi = t("investigation.band_title"),
    gSeries = t("alarm.series_title");
  const more: MenuItem[] = [
    ...transitions.map((st) => ({ group: gState, label: t(`alarm.to_${st}`), onSelect: () => setDialog(st) })),
    ...((canTake || deciding) && canClose ? [{ group: gState, label: t("alarm.close"), onSelect: () => setDialog("close") }] : []),
    ...(handled && lead ? [{ group: gOwner, label: t("alarm.assign"), onSelect: () => setDialog("assign") }] : []),
    ...(handled && a.owner && canAct ? [{ group: gOwner, label: t("alarm.release"), disabled: act.isPending,
      onSelect: () => act.mutate({ path: "release", body: { version: a.version } }) }] : []),
    ...(canRestart ? [{ group: gAi, label: t(several ? "investigation.menu_case_verdict" : "investigation.menu_start_again"),
      disabled: inv.start.isPending || (!kase && !!a.case && !inCase), onSelect: starting.start }] : []),
    ...(canRestart && several ? [{ group: gAi, label: t("investigation.menu_case_whole"), disabled: inv.start.isPending,
      onSelect: () => inv.start.mutate({ wholeCase: true }) }] : []),
    ...(occurrence && open && can("alarm.handle") ? [{ group: gSeries, label: t("alarm.separate"), disabled: act.isPending,
      onSelect: () => act.mutate({ path: "separate", body: { version: a.version } },
        { onSuccess: () => toast.success(t("alarm.separated")) }) }] : []),
  ];
  const source = t(`connector_types.${a.source_type}`, { defaultValue: a.connector.name });
  const age = open ? t("alarm.opened_ago", { age: formatRelative(a.created_at) })
    : t("alarm.closed_ago", { age: formatRelative(a.closed_at) });

  return (
    <div className="alarm-page">
      <PageHead
        crumb={kase ? <><Link to={listAddress("/cases")}>{t("cases.title")}</Link> / <span className="mono">{kase.ref}</span></>
          : <><Link to={listAddress("/alarms")}>{t("alarms.title")}</Link>{a.external_ref && <> / <span className="mono">{a.external_ref}</span></>}</>}
        title={kase ? kase.name ?? (shortName(kase.subjects) || caseName(kase)) : a.title} titleClass={`sev-mark ${kase?.severity ?? a.severity}`}
        sub={<div className="meta-line">
        <span>{a.organization.name}</span>
        {kase ? <span>{source}</span> : <span title={a.connector.name}>{source}{a.external_ref && <> {a.external_url
          ? <a className="mono src-ref" href={a.external_url} target="_blank" rel="noopener noreferrer"
              title={t("alarm.open_in_source_named", { source })}>{a.external_ref}</a>
          : <span className="mono">{a.external_ref}</span>}</>}</span>}
        <span>{kase ? t("alarm.opened_ago", { age: formatRelative(kase.created_at) }) : age}</span>
        {kase && <span>{t(`cases.status_${kase.status}`)}</span>}
        {kase?.continues && <span>{t("cases.continues")} <Link className="mono" to={`/cases/${kase.continues.id}`}>{kase.continues.ref}</Link></span>}
        {!kase && !a.case && a.follows && <span>{t("alarms.follows_case")} <Link className="mono" to={`/cases/${a.follows.id}`} title={t("cases.open_case")}>{a.follows.ref}</Link></span>}
        {!kase && a.case && <span>{t("alarms.in_case")} <Link className="mono" to={`/cases/${a.case.id}`} title={t("cases.open_case")}>{a.case.ref}</Link></span>}
        </div>}>
        <div className="head-actions">
          {more.length > 0 && <Menu label={t("alarm.more")} items={more} />}
          {!open && can("alarm.reopen") && <button className="btn primary" type="button" onClick={() => setDialog("reopen")}>{t("alarm.reopen")}</button>}
          {canTake && (
            <button className="btn primary" type="button" disabled={act.isPending} onClick={() => act.mutate({ path: "take" })}>{t("alarm.take")}</button>
          )}
          {!canTake && !deciding && canClose && <button className="btn primary" type="button" onClick={() => setDialog("close")}>{t("alarm.close")}</button>}
        </div>
      </PageHead>

      <ErrorAlert error={q.error ?? caseError ?? (inCase ? null : caseQuery.error)} />
      <AlarmProperties alarm={a} kase={kase} />
      {/* In the verdict when there is one to read; else here, in the same place of the page. */}
      {kase && !(withAi && (inv.list.isLoading || standingRun(runs)?.result?.verdict)) && <LinkedCases kase={kase} canWrite={can("alarm.handle") && open} panel />}

      {occurrence && <SeriesBand alarm={a} />}
      {withAi && !occurrence && (
        <InvestigationBand alarmId={a.id} runs={runs} inv={inv} source={source} canDecide={can("alarm.handle") && open}
          canStart={can("alarm.handle") && open} canRunPlaybooks={can("playbook.run") && open}
          scope={kase?.ref}
          newOccurrences={a.series} kase={kase} inCase={!kase && a.case ? inCase : undefined} onStart={!kase && a.case && !inCase ? undefined : starting.start} />
      )}

      <div className="tabs page-tabs" role="tablist">
        {TABS.filter((x) => (withAi && !occurrence) || !AI_TABS.includes(x)).map((x) => (
          <button key={x} role="tab" type="button" aria-selected={tab === x} onClick={() => setTab(x)}>
            {t(`alarm.tab_${x}`)}
          </button>
        ))}
      </div>

      <div className="alarm-body">
        {tab === "overview" && kase && (
          <CaseOverview kase={kase} canWrite={can("alarm.handle")} runs={withAi ? runs : undefined} />
        )}
        {tab === "overview" && !kase && (
          <Overview alarm={a} occurrence={params.get("occurrence")} onOpenRaw={() => setRaw(true)} />
        )}
        {tab === "investigation" && !occurrence && (
          <InvestigationTab alarmId={a.id} runs={runs} inv={inv} source={source} canAct={can("alarm.handle") && open} focus={focus} kase={kase} />
        )}
        {tab === "attack_graph" && !occurrence && (
          <AttackGraphTab runs={runs} onStep={(seq) => { setFocus({ seq, at: Date.now() }); setTab("investigation"); }} />
        )}
        {tab === "timeline" && (
          <section className="panel">
            <JournalTab alarmId={a.id} caseId={kase?.id} canWrite={can("alarm.handle")} />
          </section>
        )}
      </div>

      {starting.dialog}
      {raw && <RawPanel alarmId={a.id} reference={a.external_ref ?? ""} sourceUrl={a.external_url}
        source={source} onClose={closeRaw} />}
      {dialog === "close" && <CloseDialog alarm={a} pending={act.isPending} error={act.error}
        kase={kase} onSubmit={(body) => act.mutate({ path: "close", body })} onClose={() => setDialog(null)} />}
      {dialog === "reopen" && <NoteDialog title={t("alarm.reopen")} required pending={act.isPending} error={act.error}
        onSubmit={(note) => act.mutate({ path: "reopen", body: { version: a.version, note } })} onClose={() => setDialog(null)} />}
      {dialog === "assign" && <AssignDialog alarm={a} pending={act.isPending} error={act.error}
        onSubmit={(user_id) => act.mutate({ path: "assign", body: { version: a.version, user_id } })} onClose={() => setDialog(null)} />}
      {dialog && !["close", "reopen", "assign"].includes(dialog) && (
        <NoteDialog title={t(`alarm.to_${dialog}`)} pending={act.isPending} error={act.error}
          onSubmit={(note) => act.mutate({ path: "state", body: { version: a.version, state: dialog, note } })}
          onClose={() => setDialog(null)} />
      )}
    </div>
  );
}
