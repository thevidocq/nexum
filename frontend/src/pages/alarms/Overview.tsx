import { useTranslation } from "react-i18next";
import type { Alarm } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { Icon } from "../../components/Icon";
import { formatDateTime } from "../../i18n";
import { percent, useAiRuns, useAnalysis } from "./useAlarmData";

/** The alarm at a glance, read top to bottom: where it comes from, what happened, where the assessment
 *  stands, who and what is involved. Headed sections with one visual rhythm; no boxes. */
export function Overview({ alarm, onOpenJournal }: { alarm: Alarm; onOpenJournal: () => void }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const groups = new Map<string, string[]>();
  for (const e of alarm.entities) {
    const list = groups.get(e.type) ?? [];
    if (!list.includes(e.value)) list.push(e.value);
    groups.set(e.type, list);
  }
  return (
    <div className="doc overview">
      <div className="ov-source">
        <div className="ov-source-text">
          <span className="muted">{t("alarm.detected_by")}</span> <strong>{alarm.connector.name}</strong>
          {alarm.external_ref && <span className="mono muted"> · {alarm.external_ref}</span>}
          {alarm.rule_name && <span className="muted"> · {alarm.rule_name}</span>}
        </div>
        {alarm.external_url ? (
          <a className="btn small" href={alarm.external_url} target="_blank" rel="noopener noreferrer">
            {t("alarm.open_in_source_named", { source: alarm.connector.name })} <Icon name="external" size={14} />
          </a>
        ) : <span className="muted small">{t("alarm.no_source_link")}</span>}
      </div>

      <section className="ov-section">
        <h3 className="ov-h">{t("alarm.description")}</h3>
        {alarm.description ? <p className="ov-lead">{alarm.description}</p> : <p className="muted">{t("alarm.no_description")}</p>}
      </section>

      <section className="ov-section">
        <div className="ov-h-row">
          <h3 className="ov-h">{t("alarm.assessment")}</h3>
          <button type="button" className="link-btn" onClick={onOpenJournal}>{t("alarm.open_journal_analysis")}</button>
        </div>
        <Assessment alarmId={alarm.id} withAi={can("ai.use")} />
      </section>

      <section className="ov-section">
        <h3 className="ov-h">{t("alarm.involved_entities")}</h3>
        {groups.size === 0 ? <p className="muted">{t("alarm.no_entities")}</p> : (
          <dl className="ov-kv">
            {[...groups.entries()].map(([type, values]) => (
              <div key={type} className="props-row">
                <dt>{t(`entity.${type}`, { defaultValue: type })}</dt>
                <dd className="mono entity-values">{values.map((v) => <span key={v}>{v}</span>)}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <section className="ov-section">
        <h3 className="ov-h">{t("alarm.mitre")}</h3>
        {alarm.mitre_tactics.length + alarm.mitre_techniques.length === 0 ? (
          <p className="muted">{t("alarm.no_mitre")}</p>
        ) : (
          <dl className="ov-kv">
            <dt>{t("alarm.tactics")}</dt><dd>{alarm.mitre_tactics.join(", ") || "—"}</dd>
            <dt>{t("alarm.techniques")}</dt><dd className="mono">{alarm.mitre_techniques.join(", ") || "—"}</dd>
          </dl>
        )}
      </section>
    </div>
  );
}

/** Where the assessment stands: the analyst's latest analysis and the latest AI analysis, each a verdict line. */
function Assessment({ alarmId, withAi }: { alarmId: string; withAi: boolean }) {
  const { t } = useTranslation();
  const analysis = useAnalysis(alarmId);
  const ai = useAiRuns(alarmId, withAi);
  const v = analysis.data?.[0];
  const run = ai.runs.data?.find((r) => r.kind === "analysis");
  const r = run?.status === "succeeded" ? run.result : null;
  const busy = run && (run.status === "queued" || run.status === "running");
  const hypothesis = v?.hypothesis || r?.hypothesis;
  return (
    <div className="verdicts">
      <div className="verdict-line">
        <span className="verdict-who">{t("alarm.assessment_analyst")}</span>
        {v ? <span className="verdict-what">{v.proposed_outcome ? t(`outcome.${v.proposed_outcome}`) : t("alarm.no_outcome")}</span>
          : <span className="muted">{t("alarm.no_analysis_yet")}</span>}
        {v && <span className="verdict-meta">v{v.version} · {v.author_label} · {formatDateTime(v.created_at)}</span>}
      </div>
      {withAi && (
        <div className="verdict-line">
          <span className="verdict-who">{t("alarm.assessment_ai")}</span>
          {!run ? <span className="muted">{t("ai.none_yet_short")}</span>
            : busy ? <span className="muted with-spinner"><span className="spinner" aria-hidden="true" />{t("ai.running")}</span>
            : run.status === "failed" ? <span className="muted">{t("ai.failed_short")}</span>
            : <span className="verdict-what">{r?.proposed_outcome ? t(`outcome.${r.proposed_outcome}`) : t("alarm.no_outcome")}</span>}
          {r?.confidence != null && (
            <span className="confidence" title={t("ai.confidence")}>
              <span className="meter" aria-hidden="true"><span style={{ width: percent(r.confidence) }} /></span>{percent(r.confidence)}
            </span>
          )}
          {r && run && <span className="verdict-meta">{formatDateTime(run.finished_at ?? run.created_at)}</span>}
        </div>
      )}
      {hypothesis && (
        <blockquote className="ov-quote">
          <p>{hypothesis}</p>
          <footer>{t("analysis.hypothesis")} · {v?.hypothesis ? t("alarm.assessment_analyst") : t("alarm.assessment_ai")}</footer>
        </blockquote>
      )}
    </div>
  );
}
