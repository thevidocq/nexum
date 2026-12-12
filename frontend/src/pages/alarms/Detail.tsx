import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AiRunResult, Alarm, AlarmState } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Menu, type MenuItem } from "../../components/Menu";
import { formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AssignDialog, CloseDialog, NoteDialog } from "./Dialogs";
import { InvestigationBand } from "./investigation/InvestigationBand";
import { InvestigationTab } from "./investigation/InvestigationTab";
import { SeriesBand } from "./investigation/SeriesBand";
import { isBusy } from "./investigation/steps";
import { JournalTab } from "./JournalTab";
import { useInvestigations } from "./useInvestigation";
import { AlarmProperties } from "./AlarmProperties";
import { Overview } from "./Overview";
import { RawPanel } from "./RawPanel";
import { AssistantPanel } from "./AssistantPanel";
import { CaseOverview } from "../cases/CaseOverview";
import { useCaseName } from "../cases/name";
import type { CaseDetail } from "../cases/api";

// Three tabs, each thing in one place: the overview (the alarm, the assessment, the original event); with AI use, the
// investigation (how the AI reached its verdict: classification, screening, the case's chain); the timeline (the
// analyses, what analysts write and what the system records). The verdict is in the band above the tabs.
type Tab = "overview" | "investigation" | "timeline";
const TABS: Tab[] = ["overview", "investigation", "timeline"];
const AI_TABS: Tab[] = ["investigation"];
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

/** The alarm page; with `kase`, the page of that case, built on its lead alarm (the one whose investigation built
 *  the case: its verdict, state and owner are the case's): the case's name and figures in the header, the chain and
 *  the entities of all its alarms in the overview. */
export function AlarmPage({ id, kase }: { id: string; kase?: CaseDetail }) {
  const { t } = useTranslation();
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [params] = useSearchParams();
  const withAi = can("ai.use");
  const [tab, setTab] = useState<Tab>(() => initialTab(params.get("tab"), withAi));
  const [focus, setFocus] = useState<{ seq: number; at: number }>();
  const inv = useInvestigations(id, withAi, () => setTab("investigation"));
  const runs = inv.list.data ?? [];
  // One panel on the right at a time: the assistant or the original event.
  const [side, setSide] = useState<"assistant" | "raw" | null>(null);
  const assistant = side === "assistant";
  // A reply of the assistant to add as a note: the timeline's note field starts from it.
  const [noteDraft, setNoteDraft] = useState<{ text: string; at: number } | null>(null);
  const closeSide = useCallback(() => setSide(null), []);
  const [dialog, setDialog] = useState<"close" | "assign" | "reopen" | AlarmState | null>(null);
  const q = useQuery({ queryKey: ["alarm", id], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${id}`), refetchInterval: 30_000 });
  const a = q.data;
  const caseName = useCaseName();

  const refresh = (updated?: Alarm) => {
    if (updated) qc.setQueryData(["alarm", id], updated);
    void qc.invalidateQueries({ queryKey: ["alarm", id] });
    void qc.invalidateQueries({ queryKey: ["journal", id] });
    void qc.invalidateQueries({ queryKey: ["alarms"] });
    void qc.invalidateQueries({ queryKey: ["alarm-counts"] });
    if (kase) void qc.invalidateQueries({ queryKey: ["case", kase.id] });
  };
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => api.post<Alarm>(`/api/v1/alarms/${id}/${path}`, body),
    onSuccess: (updated) => { refresh(updated); setDialog(null); },
    // In a dialog the error shows there; otherwise as a notice.
    onError: (e) => { if (!dialog) toast.error(e); refresh(); },
  });

  if (q.error) return <ErrorAlert error={q.error} />;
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
  const transitions = handled && canAct ? next : [];
  // Start again from *More* once the latest investigation has a verdict (while it runs, the band has Stop; when it
  // failed or never ran, the band has the action).
  const canRestart = withAi && !occurrence && can("alarm.handle") && open && !!runs[0] && !isBusy(runs[0])
    && runs[0].status === "succeeded";
  const gState = t("alarm.state"), gOwner = t("alarm.assignment"), gAi = t("investigation.band_title"),
    gSeries = t("alarm.series_title");
  const more: MenuItem[] = [
    ...transitions.map((st) => ({ group: gState, label: t(`alarm.to_${st}`), onSelect: () => setDialog(st) })),
    ...(canTake && canClose ? [{ group: gState, label: t("alarm.close"), onSelect: () => setDialog("close") }] : []),
    ...(handled && lead ? [{ group: gOwner, label: t("alarm.assign"), onSelect: () => setDialog("assign") }] : []),
    ...(handled && a.owner && canAct ? [{ group: gOwner, label: t("alarm.release"), disabled: act.isPending,
      onSelect: () => act.mutate({ path: "release", body: { version: a.version } }) }] : []),
    ...(canRestart ? [{ group: gAi, label: t("investigation.menu_start_again"), disabled: inv.start.isPending,
      onSelect: () => inv.start.mutate(undefined) }] : []),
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
        crumb={kase ? <><Link to="/cases">{t("cases.title")}</Link> / <span className="mono">{kase.ref}</span></>
          : <><Link to="/alarms">{t("alarms.title")}</Link>{a.external_ref && <> / <span className="mono">{a.external_ref}</span></>}</>}
        title={kase ? caseName(kase.subjects) : a.title} titleClass={`sev-mark ${kase?.severity ?? a.severity}`}
        sub={<div className="meta-line">
        <span>{a.organization.name}</span>
        {kase ? <span>{source}</span> : <span title={a.connector.name}>{source}{a.external_ref && <> {a.external_url
          ? <a className="mono src-ref" href={a.external_url} target="_blank" rel="noopener noreferrer"
              title={t("alarm.open_in_source_named", { source })}>{a.external_ref}</a>
          : <span className="mono">{a.external_ref}</span>}</>}</span>}
        <span>{kase ? t("alarm.opened_ago", { age: formatRelative(kase.created_at) }) : age}</span>
        {!kase && a.case && <span>{t("alarms.in_case")} <Link className="mono" to={`/cases/${a.case.id}`} title={t("cases.open_case")}>{a.case.ref}</Link></span>}
        </div>}>
        <div className="head-actions">
          {can("ai.use") && (
            <button className="btn" type="button" aria-pressed={assistant} title={t("assistant.open")} onClick={() => setSide((o) => (o === "assistant" ? null : "assistant"))}>
              <Icon name="spark" /> {t("assistant.ai")}
            </button>
          )}
          {more.length > 0 && <Menu label={t("alarm.more")} items={more} />}
          {!open && can("alarm.reopen") && <button className="btn primary" type="button" onClick={() => setDialog("reopen")}>{t("alarm.reopen")}</button>}
          {canTake && (
            <button className="btn primary" type="button" disabled={act.isPending} onClick={() => act.mutate({ path: "take" })}>{t("alarm.take")}</button>
          )}
          {!canTake && canClose && <button className="btn primary" type="button" onClick={() => setDialog("close")}>{t("alarm.close")}</button>}
        </div>
      </PageHead>

      {occurrence && <SeriesBand alarm={a} />}
      {withAi && !occurrence && (
        <InvestigationBand alarmId={a.id} runs={runs} inv={inv} source={source} canDecide={can("alarm.handle") && open}
          canStart={can("alarm.handle") && open} canRunPlaybooks={can("playbook.run") && open}
          onStep={(seq) => { setFocus({ seq, at: Date.now() }); setTab("investigation"); }}
          scope={kase ? t("cases.scope", { ref: kase.ref, count: kase.alarm_count }) : undefined}
          newOccurrences={a.series} />
      )}

      <AlarmProperties alarm={a} kase={kase} />

      <div className="tabs page-tabs" role="tablist">
        {TABS.filter((x) => (withAi && !occurrence) || !AI_TABS.includes(x)).map((x) => (
          <button key={x} role="tab" type="button" aria-selected={tab === x} onClick={() => setTab(x)}>
            {t(`alarm.tab_${x}`)}
          </button>
        ))}
      </div>

      <div className="alarm-body">
        {tab === "overview" && kase && (
          <CaseOverview kase={kase} lead={a} canWrite={can("alarm.handle")} runs={withAi ? runs : undefined} />
        )}
        {tab === "overview" && !kase && (
          <Overview alarm={a} occurrence={params.get("occurrence")} onOpenRaw={() => setSide("raw")} />
        )}
        {tab === "investigation" && !occurrence && (
          <InvestigationTab runs={runs} inv={inv} source={source} canAct={can("alarm.handle") && open} focus={focus} kase={kase} />
        )}
        {tab === "timeline" && (
          <section className="panel">
            <JournalTab alarmId={a.id} canWrite={can("alarm.handle")} prefill={noteDraft} />
          </section>
        )}
      </div>

      {assistant && (
        <AssistantPanel alarmId={a.id} reference={a.external_ref ?? ""} canAsk={can("alarm.handle")} onClose={closeSide}
          onUse={(r) => { setNoteDraft({ text: noteText(r, t), at: Date.now() }); setTab("timeline"); toast.success(t("ai.copied")); }} />
      )}
      {side === "raw" && <RawPanel alarmId={a.id} reference={a.external_ref ?? ""} sourceUrl={a.external_url}
        source={source} onClose={closeSide} />}
      {dialog === "close" && <CloseDialog alarm={a} pending={act.isPending} error={act.error}
        onSubmit={(body) => act.mutate({ path: "close", body })} onClose={() => setDialog(null)} />}
      {dialog === "reopen" && <NoteDialog title={t("alarm.reopen")} required pending={act.isPending} error={act.error}
        onSubmit={(note) => act.mutate({ path: "reopen", body: { version: a.version, note } })} onClose={() => setDialog(null)} />}
      {dialog === "assign" && <AssignDialog alarm={a} pending={act.isPending} error={act.error}
        onSubmit={(user_id) => act.mutate({ path: "assign", body: { version: a.version, user_id } })} onClose={() => setDialog(null)} />}
      {dialog && !["close", "reopen", "assign"].includes(dialog) && (
        <NoteDialog title={t(`alarm.to_${dialog}`)} pending={act.isPending} error={act.error}
          onSubmit={(note) => act.mutate({ path: "state", body: { version: a.version, state: dialog, note: note || null } })}
          onClose={() => setDialog(null)} />
      )}
    </div>
  );
}

/** An AI reply as the text of a note: outcome and confidence, hypothesis, evidence, recommendations. */
function noteText(r: AiRunResult, t: TFunction): string {
  const head = [r.proposed_outcome ? t(`outcome.${r.proposed_outcome}`) : null,
    r.confidence != null ? `${t("ai.confidence")} ${Math.round(r.confidence * 100)}%` : null].filter(Boolean).join(" · ");
  return [head, r.hypothesis,
    r.evidence?.length ? `${t("analysis.evidence")}:\n${r.evidence.map((e) => `- ${e.finding}`).join("\n")}` : null,
    r.recommendations ? `${t("analysis.recommendations")}:\n${r.recommendations}` : null,
  ].filter(Boolean).join("\n\n");
}
