import { useTranslation } from "react-i18next";
import type { Alarm } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { formatDateTime } from "../../i18n";
import { percent, useAiRuns, useAnalysis } from "./useAlarmData";

/** The alarm at a glance, read top to bottom: what happened, where the assessment stands, what is involved. */
export function Overview({ alarm }: { alarm: Alarm }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const groups = new Map<string, string[]>();
  for (const e of alarm.entities) {
    const list = groups.get(e.type) ?? [];
    if (!list.includes(e.value)) list.push(e.value);
    groups.set(e.type, list);
  }
  return (
    <div className="doc">
      <section className="doc-section">
        <h3>{t("alarm.description")}</h3>
        {alarm.description ? <p>{alarm.description}</p> : <p className="muted">{t("alarm.no_description")}</p>}
      </section>

      <section className="doc-section">
        <h3>{t("alarm.assessment")}</h3>
        <Assessment alarmId={alarm.id} withAi={can("ai.use")} />
      </section>

      <section className="doc-section">
        <h3>{t("alarm.involved_entities")}</h3>
        {groups.size === 0 ? <p className="muted">{t("alarm.no_entities")}</p> : (
          <dl className="props">
            {[...groups.entries()].map(([type, values]) => (
              <div key={type} className="props-row">
                <dt>{t(`entity.${type}`, { defaultValue: type })}</dt>
                <dd className="mono entity-values">{values.map((v) => <span key={v}>{v}</span>)}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <section className="doc-section">
        <h3>{t("alarm.mitre")}</h3>
        {alarm.mitre_tactics.length + alarm.mitre_techniques.length === 0 ? (
          <p className="muted">{t("alarm.no_mitre")}</p>
        ) : (
          <dl className="props">
            <dt>{t("alarm.tactics")}</dt><dd>{alarm.mitre_tactics.join(", ") || "—"}</dd>
            <dt>{t("alarm.techniques")}</dt><dd className="mono">{alarm.mitre_techniques.join(", ") || "—"}</dd>
          </dl>
        )}
      </section>
    </div>
  );
}

/** Where the assessment stands, in two lines: the analyst's latest analysis and the latest AI analysis. */
function Assessment({ alarmId, withAi }: { alarmId: string; withAi: boolean }) {
  const { t } = useTranslation();
  const analysis = useAnalysis(alarmId);
  const ai = useAiRuns(alarmId, withAi);
  const v = analysis.data?.[0];
  const run = ai.runs.data?.find((r) => r.kind === "analysis");
  const r = run?.status === "succeeded" ? run.result : null;
  const hypothesis = v?.hypothesis || r?.hypothesis;
  return (
    <>
      <dl className="props">
        <dt>{t("alarm.assessment_analyst")}</dt>
        <dd>
          {v ? <>{v.proposed_outcome ? t(`outcome.${v.proposed_outcome}`) : t("alarm.no_outcome")}
            <span className="muted"> · v{v.version}, {v.author_label}, {formatDateTime(v.created_at)}</span></>
            : <span className="muted">{t("alarm.no_analysis_yet")}</span>}
        </dd>
        {withAi && <>
          <dt>{t("alarm.assessment_ai")}</dt>
          <dd>
            {!run ? <span className="muted">{t("ai.none_yet_short")}</span>
              : run.status === "queued" || run.status === "running" ? <span className="muted">{t("ai.running")}</span>
              : run.status === "failed" ? <span className="muted">{t("ai.failed_short")}</span>
              : <>{r?.proposed_outcome ? t(`outcome.${r.proposed_outcome}`) : t("alarm.no_outcome")}
                <span className="muted">{r?.confidence != null && ` · ${t("ai.confidence").toLowerCase()} ${percent(r.confidence)}`}
                  {" · "}{formatDateTime(run.finished_at ?? run.created_at)}</span></>}
          </dd>
        </>}
      </dl>
      {hypothesis && (
        <div className="doc-quote">
          <div className="muted small">{t("analysis.hypothesis")} · {v?.hypothesis ? t("alarm.assessment_analyst") : t("alarm.assessment_ai")}</div>
          <p>{hypothesis}</p>
        </div>
      )}
    </>
  );
}
