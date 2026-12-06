import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Alarm, AlarmState, AuditRecord } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { SeverityLabel, StateTag } from "../../components/AlarmBits";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { formatDateTime } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { AnalysisTab } from "./AnalysisTab";
import { AssignDialog, CloseDialog, NoteDialog } from "./Dialogs";
import { JournalTab } from "./JournalTab";

type Tab = "journal" | "analysis" | "entities" | "raw" | "audit";
const NEXT: Partial<Record<AlarmState, AlarmState[]>> = {
  acknowledged: ["in_progress"],
  in_progress: ["waiting_customer", "escalated"],
  waiting_customer: ["in_progress", "escalated"],
  escalated: ["in_progress", "waiting_customer"],
};

function Stepper({ alarm }: { alarm: Alarm }) {
  const { t } = useTranslation();
  const order: AlarmState[][] = [["new"], ["acknowledged"], ["in_progress", "waiting_customer", "escalated"], ["closed"]];
  const reached = order.findIndex((g) => g.includes(alarm.state));
  const labels = ["state.new", "state.acknowledged", "alarm.phase_handling", "state.closed"];
  const subs = [formatDateTime(alarm.created_at), alarm.acknowledged_at ? formatDateTime(alarm.acknowledged_at) : "",
    reached === 2 ? t(`state.${alarm.state}`) : "", alarm.closed_at ? formatDateTime(alarm.closed_at) : ""];
  return (
    <ol className="stepper" aria-label={t("alarm.progress")}>
      {labels.map((l, i) => (
        <li key={l} className={i <= reached ? "done" : ""} aria-current={i === reached ? "step" : undefined}>
          {t(l)}<div className="sub">{subs[i] || " "}</div>
        </li>
      ))}
    </ol>
  );
}

export function AlarmDetail() {
  const { id = "" } = useParams();
  const { t } = useTranslation();
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [tab, setTab] = useState<Tab>("journal");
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

  return (
    <>
      <PageHead crumb={t("nav.operations")} title={a.title}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {open && !a.owner && can("alarm.handle") && (
            <button className="btn primary" type="button" disabled={act.isPending} onClick={() => act.mutate({ path: "take" })}>{t("alarm.take")}</button>
          )}
          {open && canAct && next.map((s) => (
            <button key={s} className="btn" type="button" onClick={() => setDialog(s)}>{t(`alarm.to_${s}`)}</button>
          ))}
          {open && lead && <button className="btn" type="button" onClick={() => setDialog("assign")}>{t("alarm.assign")}</button>}
          {open && a.owner && canAct && (
            <button className="btn" type="button" disabled={act.isPending} onClick={() => act.mutate({ path: "release", body: { version: a.version } })}>{t("alarm.release")}</button>
          )}
          {open && can("alarm.close") && (!a.owner || mine || lead) && (
            <button className="btn" type="button" onClick={() => setDialog("close")}>{t("alarm.close")}</button>
          )}
          {!open && can("alarm.reopen") && <button className="btn" type="button" onClick={() => setDialog("reopen")}>{t("alarm.reopen")}</button>}
        </div>
      </PageHead>

      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginTop: -6 }}>
        <Link to="/alarms" className="muted" style={{ fontSize: 12 }}>{t("alarms.title")}</Link>
        <span className="muted">/</span>
        <SeverityLabel severity={a.severity} />
        <StateTag state={a.state} />
        {a.outcome && <span className="tag">{t(`outcome.${a.outcome}`)}</span>}
        <span className="tag">{a.customer.name}</span>
        <span className="tag">{a.connector.name}{a.external_ref ? ` · ${a.external_ref}` : ""}</span>
        {a.mitre_tactics.map((x) => <span key={x} className="tag mono">{x}</span>)}
        {a.external_url && (
          <a href={a.external_url} target="_blank" rel="noopener noreferrer" style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 12 }}>
            {t("alarm.open_in_source")} <Icon name="external" size={14} />
          </a>
        )}
      </div>

      <Stepper alarm={a} />

      <div className="split">
        <section className="panel primary">
          <div className="tabs" role="tablist" style={{ padding: "0 8px" }}>
            {(["journal", "analysis", "entities", "raw", "audit"] as Tab[]).map((x) => (
              <button key={x} role="tab" type="button" aria-selected={tab === x} onClick={() => setTab(x)}>
                {t(`alarm.tab_${x}`)}{x === "entities" && <span className="count">{a.entities.length}</span>}
              </button>
            ))}
          </div>
          {tab === "journal" && <JournalTab alarmId={a.id} canWrite={can("alarm.handle")} />}
          {tab === "analysis" && <AnalysisTab alarmId={a.id} canWrite={can("alarm.handle")} />}
          {tab === "entities" && <Entities alarm={a} />}
          {tab === "raw" && <Raw alarmId={a.id} />}
          {tab === "audit" && <AlarmAudit alarmId={a.id} />}
        </section>
        <aside className="aside">
          <section className="panel">
            <div className="panel-head">{t("alarm.details")}</div>
            <dl className="props" style={{ padding: "10px 16px 14px", gridTemplateColumns: "140px 1fr" }}>
              <dt>{t("alarm.state")}</dt><dd>{t(`state.${a.state}`)}</dd>
              <dt>{t("alarm.owner")}</dt><dd className={a.owner ? "" : "unassigned"}>{a.owner?.name ?? t("alarm.unassigned")}</dd>
              <dt>{t("alarm.customer")}</dt><dd>{a.customer.name}</dd>
              <dt>{t("alarm.source")}</dt><dd>{a.connector.name}</dd>
              <dt>{t("alarm.reference")}</dt><dd className="mono">{a.external_ref ?? "—"}</dd>
              <dt>{t("alarm.source_severity")}</dt><dd>{a.source_severity ?? "—"} → {t(`severity.${a.severity}`)}</dd>
              <dt>{t("alarm.source_status")}</dt><dd>{a.source_status ?? "—"}</dd>
              {a.products.length > 0 && <><dt>{t("alarm.products")}</dt><dd>{a.products.join(", ")}</dd></>}
              <dt>{t("alarm.first_event")}</dt><dd className="mono">{formatDateTime(a.first_event_at)}</dd>
              <dt>{t("alarm.last_event")}</dt><dd className="mono">{formatDateTime(a.last_event_at)}</dd>
              <dt>{t("alarm.created_at_source")}</dt><dd className="mono">{formatDateTime(a.source_created_at)}</dd>
              <dt>{t("alarm.imported_at")}</dt><dd className="mono">{formatDateTime(a.created_at)}</dd>
              {a.outcome && <><dt>{t("alarm.outcome")}</dt><dd>{t(`outcome.${a.outcome}`)}</dd></>}
              {a.duplicate_of && <><dt>{t("alarm.duplicate_of")}</dt><dd><Link to={`/alarms/${a.duplicate_of}`}>{t("alarm.open_original")}</Link></dd></>}
            </dl>
          </section>
          {a.description && (
            <section className="panel">
              <div className="panel-head">{t("alarm.description")}</div>
              <div className="panel-body" style={{ whiteSpace: "pre-wrap", lineHeight: 1.55 }}>{a.description}</div>
            </section>
          )}
        </aside>
      </div>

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
              <td className="mono" style={{ wordBreak: "break-all" }}>{e.value}</td>
              <td className="muted mono" style={{ fontSize: 12 }}>{e.details ? Object.entries(e.details).filter(([k]) => k !== "kind").map(([k, v]) => `${k}: ${String(v)}`).join(" · ") : ""}</td>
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
    <div className="panel-body">
      <ErrorAlert error={q.error} />
      {q.data !== undefined && <pre className="raw">{JSON.stringify(q.data, null, 2)}</pre>}
    </div>
  );
}

function AlarmAudit({ alarmId }: { alarmId: string }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["alarm-audit", alarmId], queryFn: () => api.get<AuditRecord[]>(`/api/v1/alarms/${alarmId}/audit`) });
  return (
    <div className="table-wrap">
      <ErrorAlert error={q.error} />
      <table className="tbl">
        <thead><tr><th>{t("audit.time")}</th><th>{t("audit.actor")}</th><th>{t("audit.action")}</th><th>{t("audit.changes")}</th></tr></thead>
        <tbody>
          {q.data?.map((r) => (
            <tr key={r.id}>
              <td className="mono muted">{formatDateTime(r.ts)}</td>
              <td>{r.actor_label ?? "—"}</td>
              <td className="mono">{r.action}</td>
              <td className="mono muted" style={{ fontSize: 12 }}>{r.changes ? JSON.stringify(r.changes) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
