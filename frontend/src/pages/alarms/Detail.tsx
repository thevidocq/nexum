import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AiRunResult, Alarm, AlarmState, AuditRecord } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Menu, type MenuItem } from "../../components/Menu";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AnalysisTab } from "./AnalysisTab";
import { AssignDialog, CloseDialog, NoteDialog } from "./Dialogs";
import { JournalTab } from "./JournalTab";
import { AlarmProperties } from "./AlarmProperties";
import { Overview } from "./Overview";
import { RelatedAlarms } from "./RelatedAlarms";
import { AssistantPanel } from "./AssistantPanel";
import { Changes } from "../../components/Changes";

// Overview first; the journal holds the analyses and what analysts write; what the system records is in Activity, last.
// Entities are part of the overview.
type Tab = "overview" | "journal" | "raw" | "activity";
const TABS: Tab[] = ["overview", "journal", "raw", "activity"];
const NEXT: Partial<Record<AlarmState, AlarmState[]>> = {
  acknowledged: ["in_progress"],
  in_progress: ["waiting_organization", "escalated"],
  waiting_organization: ["in_progress", "escalated"],
  escalated: ["in_progress", "waiting_organization"],
};

/** The alarm page. Keyed by the alarm id: opening another alarm (a related one) starts from a clean page, so no tab,
 *  dialog, AI draft or form of the previous alarm carries over. */
export function AlarmDetail() {
  const { id = "" } = useParams();
  return <AlarmPage key={id} id={id} />;
}

function AlarmPage({ id }: { id: string }) {
  const { t } = useTranslation();
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [tab, setTab] = useState<Tab>("overview");
  const [assistant, setAssistant] = useState(false);
  const [draft, setDraft] = useState<AiRunResult | null>(null);
  const [compose, setCompose] = useState(false);
  const closeAssistant = useCallback(() => setAssistant(false), []);
  const [dialog, setDialog] = useState<"close" | "assign" | "reopen" | AlarmState | null>(null);
  const q = useQuery({ queryKey: ["alarm", id], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${id}`), refetchInterval: 30_000 });
  const a = q.data;

  const refresh = (updated?: Alarm) => {
    if (updated) qc.setQueryData(["alarm", id], updated);
    void qc.invalidateQueries({ queryKey: ["alarm", id] });
    void qc.invalidateQueries({ queryKey: ["journal", id] });
    void qc.invalidateQueries({ queryKey: ["alarm-audit", id] });
    void qc.invalidateQueries({ queryKey: ["alarms"] });
    void qc.invalidateQueries({ queryKey: ["alarm-counts"] });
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

  // Compact, on the title's line: the state changes in a *State* menu, the AI, *More* (assignment and the
  // rest), then one primary action.
  const canTake = open && !a.owner && can("alarm.handle");
  const canClose = open && can("alarm.close") && (!a.owner || mine || lead);
  const transitions = open && canAct ? next : [];
  const more: MenuItem[] = [
    ...(open && lead ? [{ label: t("alarm.assign"), onSelect: () => setDialog("assign") }] : []),
    ...(open && a.owner && canAct ? [{ label: t("alarm.release"), disabled: act.isPending,
      onSelect: () => act.mutate({ path: "release", body: { version: a.version } }) }] : []),
    ...(canTake && canClose ? [{ label: t("alarm.close"), onSelect: () => setDialog("close") }] : []),
  ];
  const source = t(`connector_types.${a.source_type}`, { defaultValue: a.connector.name });
  const age = open ? t("alarm.opened_ago", { age: formatRelative(a.created_at) })
    : t("alarm.closed_ago", { age: formatRelative(a.closed_at) });

  return (
    <div className="alarm-page">
      <PageHead crumb={<><Link to="/alarms">{t("alarms.title")}</Link>{a.external_ref && <> / <span className="mono">{a.external_ref}</span></>}</>} title={a.title} titleClass={`sev-mark ${a.severity}`}
        sub={<div className="meta-line">
        <span>{a.organization.name}</span>
        <span title={a.connector.name}>{source}{a.external_ref && <> {a.external_url
          ? <a className="mono src-ref" href={a.external_url} target="_blank" rel="noopener noreferrer"
              title={t("alarm.open_in_source_named", { source })}>{a.external_ref}</a>
          : <span className="mono">{a.external_ref}</span>}</>}</span>
        <span>{age}</span>
        </div>}>
        <div className="head-actions">
          {transitions.length > 0 && (
            <Menu label={t("alarm.state")} items={transitions.map((st) => ({ label: t(`alarm.to_${st}`), onSelect: () => setDialog(st) }))} />
          )}
          {can("ai.use") && (
            <button className="btn" type="button" aria-pressed={assistant} title={t("assistant.open")} onClick={() => setAssistant((o) => !o)}>
              <Icon name="spark" /> {t("assistant.ai")}
            </button>
          )}
          {!open && can("alarm.reopen") && <button className="btn" type="button" onClick={() => setDialog("reopen")}>{t("alarm.reopen")}</button>}
          {more.length > 0 && <Menu label={t("alarm.more")} items={more} />}
          {canTake && (
            <button className="btn primary" type="button" disabled={act.isPending} onClick={() => act.mutate({ path: "take" })}>{t("alarm.take")}</button>
          )}
          {!canTake && canClose && <button className="btn primary" type="button" onClick={() => setDialog("close")}>{t("alarm.close")}</button>}
        </div>
      </PageHead>

      <AlarmProperties alarm={a} />

      <div className="tabs page-tabs" role="tablist">
        {TABS.map((x) => (
          <button key={x} role="tab" type="button" aria-selected={tab === x} onClick={() => setTab(x)}>
            {t(`alarm.tab_${x}`)}
          </button>
        ))}
      </div>

      <div className="alarm-body">
        {tab === "overview" && (
          <Overview alarm={a} canWrite={can("alarm.handle")} withAi={can("ai.use")} onOpenRaw={() => setTab("raw")}
            onNewAnalysis={() => { setCompose(true); setTab("journal"); }} onOpenAnalyses={() => setTab("journal")} />
        )}
        {tab === "journal" && (
          <section className="panel">
            <AnalysisTab alarmId={a.id} canWrite={can("alarm.handle")} draft={draft} compose={compose} onComposed={() => setCompose(false)} />
            <JournalTab alarmId={a.id} canWrite={can("alarm.handle")} />
          </section>
        )}
        {tab === "activity" && (
          <section className="panel">
            <JournalTab alarmId={a.id} canWrite={false} mode="activity" />
            <ChangeLog alarmId={a.id} />
          </section>
        )}
        {tab === "raw" && <section className="panel"><Raw alarmId={a.id} /></section>}
      </div>
      {tab === "overview" && <RelatedAlarms alarmId={a.id} reference={a.external_ref} />}

      {assistant && (
        <AssistantPanel alarmId={a.id} reference={a.external_ref ?? ""} canAsk={can("alarm.handle")} onClose={closeAssistant}
          onUse={(r) => { setDraft(r); setTab("journal"); toast.success(t("ai.copied")); }} />
      )}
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

function Raw({ alarmId }: { alarmId: string }) {
  const q = useQuery({ queryKey: ["alarm-raw", alarmId], queryFn: () => api.get<unknown>(`/api/v1/alarms/${alarmId}/raw`) });
  return (
    <div className="doc">
      <ErrorAlert error={q.error} />
      {q.data !== undefined && <pre className="raw">{JSON.stringify(q.data, null, 2)}</pre>}
    </div>
  );
}

/** The audit trail of the alarm, folded under the journal: available for review, out of the way of the analysis. */
function ChangeLog({ alarmId }: { alarmId: string }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["alarm-audit", alarmId],
    queryFn: () => api.get<AuditRecord[]>(`/api/v1/alarms/${alarmId}/audit`) });
  return (
    <details className="change-log">
      <summary>
        <Icon name="chevron" size={16} />
        {t("alarm.change_log")}
        {q.data && <span className="muted">{t("alarm.change_log_count", { count: q.data.length })}</span>}
      </summary>
      <ErrorAlert error={q.error} />
      {q.data?.length === 0 ? <p className="muted change-log-empty">{t("alarm.change_log_empty")}</p> : (
      <div className="table-wrap">
        <table className="tbl">
          <thead><tr><th>{t("audit.time")}</th><th>{t("audit.actor")}</th><th>{t("audit.action")}</th><th>{t("audit.changes")}</th></tr></thead>
          <tbody>
            {q.data?.map((r) => (
              <tr key={r.id}>
                <td className="mono muted nowrap">{formatDateTime(r.ts)}</td>
                <td className="nowrap">{r.actor_label ?? "—"}</td>
                <td title={r.action}>{t(`audit_actions.${r.action}`, { defaultValue: r.action })}</td>
                <td className="muted" style={{ fontSize: 12 }}><Changes changes={r.changes} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      )}
    </details>
  );
}
