import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AiRunResult, Alarm, AlarmState, AuditRecord } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { SeverityLabel, StateTag } from "../../components/AlarmBits";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Menu, type MenuItem } from "../../components/Menu";
import { formatDateTime } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AnalysisTab } from "./AnalysisTab";
import { AssignDialog, CloseDialog, NoteDialog } from "./Dialogs";
import { JournalTab } from "./JournalTab";
import { Overview } from "./Overview";
import { RecentActivity } from "./RecentActivity";
import { AssistantPanel } from "./AssistantPanel";
import { Changes } from "../../components/Changes";

// The analysis and the journal are one tab: the analyst records findings and outcome there; the change log comes last.
type Tab = "overview" | "journal" | "entities" | "raw" | "activity";
// The journal holds the analysis and what analysts write; what the system records is in Activity, last.
const TABS: Tab[] = ["overview", "journal", "entities", "raw", "activity"];
const NEXT: Partial<Record<AlarmState, AlarmState[]>> = {
  acknowledged: ["in_progress"],
  in_progress: ["waiting_organization", "escalated"],
  waiting_organization: ["in_progress", "escalated"],
  escalated: ["in_progress", "waiting_organization"],
};

export function AlarmDetail() {
  const { id = "" } = useParams();
  const { t } = useTranslation();
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [tab, setTab] = useState<Tab>("overview");
  const [assistant, setAssistant] = useState(false);
  const [draft, setDraft] = useState<AiRunResult | null>(null);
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

  // One primary action; the others in a menu.
  const canTake = open && !a.owner && can("alarm.handle");
  const canClose = open && can("alarm.close") && (!a.owner || mine || lead);
  const more: MenuItem[] = [
    ...(open && canAct ? next.map((s) => ({ label: t(`alarm.to_${s}`), onSelect: () => setDialog(s) })) : []),
    ...(open && lead ? [{ label: t("alarm.assign"), onSelect: () => setDialog("assign") }] : []),
    ...(open && a.owner && canAct ? [{ label: t("alarm.release"), disabled: act.isPending,
      onSelect: () => act.mutate({ path: "release", body: { version: a.version } }) }] : []),
    ...(canTake && canClose ? [{ label: t("alarm.close"), onSelect: () => setDialog("close") }] : []),
  ];

  return (
    <>
      <PageHead crumb={<><Link to="/alarms">{t("alarms.title")}</Link>{a.external_ref && <> / <span className="mono">{a.external_ref}</span></>}</>} title={a.title} titleClass={`sev-mark ${a.severity}`}
        sub={<div className="meta-line">
        <SeverityLabel severity={a.severity} />
        <StateTag state={a.state} />
        <span className={a.owner ? "" : "unassigned"}>{a.owner?.name ?? t("alarm.unassigned")}</span>
        <span>{a.organization.name}</span>
        {a.outcome && <span>{t(`outcome.${a.outcome}`)}</span>}
        </div>}>
        <div style={{ display: "flex", gap: 8 }}>
          {canTake && (
            <button className="btn primary" type="button" disabled={act.isPending} onClick={() => act.mutate({ path: "take" })}>{t("alarm.take")}</button>
          )}
          {!canTake && canClose && <button className="btn primary" type="button" onClick={() => setDialog("close")}>{t("alarm.close")}</button>}
          {!open && can("alarm.reopen") && <button className="btn" type="button" onClick={() => setDialog("reopen")}>{t("alarm.reopen")}</button>}
          {can("ai.use") && (
            <button className="btn" type="button" aria-pressed={assistant} onClick={() => setAssistant((o) => !o)}>
              <Icon name="spark" /> {t("assistant.open")}
            </button>
          )}
          <Menu label={t("alarm.more")} items={more} />
        </div>
      </PageHead>

      <div className="alarm-layout">
        <section className="panel">
          <div className="tabs panel-tabs" role="tablist">
            {TABS.map((x) => (
              <button key={x} role="tab" type="button" aria-selected={tab === x} onClick={() => setTab(x)}>
                {t(`alarm.tab_${x}`)}{x === "entities" && <span className="count">{a.entities.length}</span>}
              </button>
            ))}
          </div>
          {tab === "overview" && <Overview alarm={a} onOpenJournal={() => setTab("journal")} />}
          {tab === "entities" && <Entities alarm={a} />}
          {tab === "journal" && <>
            <AnalysisTab alarmId={a.id} canWrite={can("alarm.handle")} draft={draft} />
            <JournalTab alarmId={a.id} canWrite={can("alarm.handle")} />
          </>}
          {tab === "activity" && <>
            <JournalTab alarmId={a.id} canWrite={false} mode="activity" />
            <ChangeLog alarmId={a.id} />
          </>}
          {tab === "raw" && <Raw alarmId={a.id} />}
        </section>
        <aside className="alarm-aside">
          <section className="panel">
            <div className="panel-head">{t("alarm.details")}</div>
            <dl className="props side-props">
              <dt>{t("alarm.state")}</dt><dd>{t(`state.${a.state}`)}</dd>
              <dt>{t("alarm.severity")}</dt><dd>{t(`severity.${a.severity}`)}{a.source_severity && <span className="muted"> · {a.source_severity}</span>}</dd>
              <dt>{t("alarm.owner")}</dt><dd className={a.owner ? "" : "unassigned"}>{a.owner?.name ?? t("alarm.unassigned")}</dd>
              <dt>{t("alarm.organization")}</dt><dd>{a.organization.name}</dd>
              <dt>{t("alarm.source")}</dt><dd>
                {a.external_url
                  ? <a href={a.external_url} target="_blank" rel="noopener noreferrer" className="ext-link">{a.connector.name} <Icon name="external" size={13} /></a>
                  : a.connector.name}
              </dd>
              <dt>{t("alarm.reference")}</dt><dd className="mono">{a.external_ref ?? "—"}</dd>
              <dt>{t("alarm.source_status")}</dt><dd>{a.source_status ?? "—"}</dd>
              {a.products.length > 0 && <><dt>{t("alarm.products")}</dt><dd>{a.products.join(", ")}</dd></>}
              <dt>{t("alarm.first_event")}</dt><dd className="mono">{formatDateTime(a.first_event_at)}</dd>
              <dt>{t("alarm.last_event")}</dt><dd className="mono">{formatDateTime(a.last_event_at)}</dd>
              <dt>{t("alarm.imported_at")}</dt><dd className="mono">{formatDateTime(a.created_at)}</dd>
              {a.outcome && <><dt>{t("alarm.outcome")}</dt><dd>{t(`outcome.${a.outcome}`)}</dd></>}
              {a.duplicate_of && <><dt>{t("alarm.duplicate_of")}</dt><dd><Link to={`/alarms/${a.duplicate_of}`}>{t("alarm.open_original")}</Link></dd></>}
            </dl>
          </section>
          <RecentActivity alarmId={a.id} onOpen={() => setTab("journal")} />
        </aside>
      </div>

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
    </>
  );
}

function Entities({ alarm }: { alarm: Alarm }) {
  const { t } = useTranslation();
  if (!alarm.entities.length) return <div className="empty">{t("alarm.no_entities")}</div>;
  return (
    <div className="table-wrap">
      <table className="tbl">
        <thead><tr><th>{t("alarm.entity_type")}</th><th>{t("alarm.entity_value")}</th><th>{t("alarm.entity_details")}</th></tr></thead>
        <tbody>
          {alarm.entities.map((e, i) => (
            <tr key={i}>
              <td>{t(`entity.${e.type}`, { defaultValue: e.type })}</td>
              <td className="mono wrap entity-value">{e.value}</td>
              <td className="muted wrap entity-details">{e.details ? Object.entries(e.details).filter(([k]) => k !== "kind").map(([k, v]) => `${k}: ${String(v)}`).join(" · ") : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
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
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ["alarm-audit", alarmId], enabled: open,
    queryFn: () => api.get<AuditRecord[]>(`/api/v1/alarms/${alarmId}/audit`) });
  return (
    <details className="change-log" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>{t("alarm.change_log")}<span className="muted">{t("alarm.change_log_hint")}</span></summary>
      <ErrorAlert error={q.error} />
      <div className="table-wrap">
        <table className="tbl">
          <thead><tr><th>{t("audit.time")}</th><th>{t("audit.actor")}</th><th>{t("audit.action")}</th><th>{t("audit.changes")}</th></tr></thead>
          <tbody>
            {q.data?.map((r) => (
              <tr key={r.id}>
                <td className="mono muted nowrap">{formatDateTime(r.ts)}</td>
                <td className="nowrap">{r.actor_label ?? "—"}</td>
                <td className="mono">{r.action}</td>
                <td className="muted" style={{ fontSize: 12 }}><Changes changes={r.changes} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
