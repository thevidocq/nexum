import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiRun, Alarm, AnalysisVersion } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";

/** The alarm at a glance: what the source says, where the assessment stands, who and what is involved. */
export function Overview({ alarm, onOpen }: { alarm: Alarm; onOpen: (tab: "analysis" | "entities") => void }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  return (
    <div className="overview">
      <section className="ov-block">
        <h3>{t("alarm.description")}</h3>
        {alarm.description
          ? <p className="ov-text">{alarm.description}</p>
          : <p className="muted">{t("alarm.no_description")}</p>}
      </section>

      <section className="ov-block">
        <h3>{t("alarm.assessment")}</h3>
        <div className="assess-grid">
          <AnalystAssessment alarmId={alarm.id} onOpen={() => onOpen("analysis")} canWrite={can("alarm.handle")} />
          {can("ai.use") && <AiAssessment alarmId={alarm.id} canRun={can("alarm.handle")} onOpen={() => onOpen("analysis")} />}
        </div>
      </section>

      <section className="ov-block">
        <div className="ov-head">
          <h3>{t("alarm.involved_entities")}</h3>
          {alarm.entities.length > 0 && (
            <button type="button" className="link-btn" onClick={() => onOpen("entities")}>{t("alarm.all_entities")}</button>
          )}
        </div>
        <EntityGroups alarm={alarm} />
      </section>

      <section className="ov-block">
        <h3>{t("alarm.mitre")}</h3>
        {alarm.mitre_tactics.length + alarm.mitre_techniques.length === 0 ? (
          <p className="muted">{t("alarm.no_mitre")}</p>
        ) : (
          <dl className="kv">
            <dt>{t("alarm.tactics")}</dt><dd>{alarm.mitre_tactics.join(", ") || "—"}</dd>
            <dt>{t("alarm.techniques")}</dt><dd className="mono">{alarm.mitre_techniques.join(", ") || "—"}</dd>
          </dl>
        )}
      </section>
    </div>
  );
}

function AnalystAssessment({ alarmId, onOpen, canWrite }: { alarmId: string; onOpen: () => void; canWrite: boolean }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["analysis", alarmId], queryFn: () => api.get<AnalysisVersion[]>(`/api/v1/alarms/${alarmId}/analysis`) });
  const v = q.data?.[0];
  return (
    <div className="assess">
      <div className="assess-head">
        <span className="assess-title">{t("alarm.analyst_assessment")}</span>
        {v && <span className="muted">{t("alarm.version_by", { n: v.version, author: v.author_label })} · {formatDateTime(v.created_at)}</span>}
      </div>
      <ErrorAlert error={q.error} />
      {v ? (
        <>
          <div className="verdict">
            <span className="verdict-label">{t("analysis.proposed_outcome")}</span>
            <span className="verdict-value">{v.proposed_outcome ? t(`outcome.${v.proposed_outcome}`) : "—"}</span>
          </div>
          {v.hypothesis && <p className="ov-text clamp">{v.hypothesis}</p>}
        </>
      ) : q.data && <p className="muted">{t("alarm.no_analysis_yet")}</p>}
      <div className="assess-foot">
        <button type="button" className="link-btn" onClick={onOpen}>
          {v || !canWrite ? t("alarm.open_analysis") : t("alarm.write_analysis")}
        </button>
      </div>
    </div>
  );
}

function AiAssessment({ alarmId, canRun, onOpen }: { alarmId: string; canRun: boolean; onOpen: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["ai-runs", alarmId],
    queryFn: () => api.get<AiRun[]>(`/api/v1/alarms/${alarmId}/ai-runs`),
    refetchInterval: (query) => (query.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 3000 : false),
  });
  const start = useMutation({
    mutationFn: () => api.post<AiRun>(`/api/v1/alarms/${alarmId}/ai-runs`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ai-runs", alarmId] }),
  });
  const run = q.data?.[0];
  const busy = run && (run.status === "queued" || run.status === "running");
  const r = run?.status === "succeeded" ? run.result : null;
  return (
    <div className="assess">
      <div className="assess-head">
        <span className="assess-title">{t("alarm.ai_assessment")}</span>
        {run && <span className="muted">{t(`ai.mode_${run.mode}`)} · {formatDateTime(run.finished_at ?? run.created_at)}</span>}
      </div>
      <ErrorAlert error={q.error ?? start.error} />
      {q.data && !run && <p className="muted">{t("ai.none_yet")}</p>}
      {busy && <p className="muted">{t(run.status === "queued" ? "ai.queued" : "ai.running")}</p>}
      {run?.status === "failed" && (
        <p className="danger-text">{t(`errors.${run.error_code}`, { defaultValue: run.error_message ?? run.error_code ?? "" })}</p>
      )}
      {r && (
        <>
          <div className="verdict">
            <span className="verdict-label">{t("analysis.proposed_outcome")}</span>
            <span className="verdict-value">{r.proposed_outcome ? t(`outcome.${r.proposed_outcome}`) : "—"}</span>
            {r.confidence != null && (
              <span className="confidence" title={t("ai.confidence")}>
                <span className="meter" aria-hidden="true"><span style={{ width: `${Math.round(r.confidence * 100)}%` }} /></span>
                <span className="mono">{Math.round(r.confidence * 100)}%</span>
              </span>
            )}
          </div>
          {r.hypothesis && <p className="ov-text clamp">{r.hypothesis}</p>}
        </>
      )}
      <div className="assess-foot">
        {r && <button type="button" className="link-btn" onClick={onOpen}>{t("alarm.open_analysis")}</button>}
        {canRun && !busy && (
          <button type="button" className="link-btn" disabled={start.isPending} onClick={() => start.mutate()}>
            {run ? t("ai.run_again") : t("ai.run")}
          </button>
        )}
      </div>
    </div>
  );
}

function EntityGroups({ alarm }: { alarm: Alarm }) {
  const { t } = useTranslation();
  if (!alarm.entities.length) return <p className="muted">{t("alarm.no_entities")}</p>;
  const groups = new Map<string, string[]>();
  for (const e of alarm.entities) {
    const list = groups.get(e.type) ?? [];
    if (!list.includes(e.value)) list.push(e.value);
    groups.set(e.type, list);
  }
  return (
    <dl className="kv">
      {[...groups.entries()].map(([type, values]) => (
        <div key={type} className="kv-row">
          <dt>{t(`entity.${type}`, { defaultValue: type })}<span className="muted"> {values.length}</span></dt>
          <dd className="mono entity-values">{values.map((v) => <span key={v}>{v}</span>)}</dd>
        </div>
      ))}
    </dl>
  );
}
