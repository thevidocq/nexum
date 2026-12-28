import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { AiValues } from "../../api/types";
import { Row, SetSection, Toggle } from "./SettingsLayout";
import { IntInput } from "./IntInput";

type Correlation = AiValues["correlation"];
const ENTITIES: Correlation["group_entities"] = ["account", "host", "ip", "mailbox"];

/** Settings › AI analysis › Duplicates and cases: duplicates, grouping into cases at arrival (entities, times on the
 *  event time, caps, closed cases) and the case verdict (docs/DESIGN.md, *Cases: grouped at arrival*). */
export function CorrelationSettings({ value, readOnly, status, onChange }: {
  value: Correlation; readOnly: boolean; status: ReactNode; onChange: (patch: Partial<Correlation>) => void;
}) {
  const { t } = useTranslation();
  const off = readOnly || !value.enabled;
  const grouping = off || !value.grouping;
  const num = (key: keyof Correlation, label: string, min: number, max: number, disabled: boolean, hint?: string) => (
    <Row label={t(label)} hint={hint ? t(hint) : undefined}>
      <IntInput min={min} max={max} disabled={disabled}
        value={value[key] as number} onChange={(n) => onChange({ [key]: n })} />
    </Row>
  );
  const toggle = (e: Correlation["group_entities"][number], on: boolean) =>
    onChange({ group_entities: on ? [...value.group_entities, e] : value.group_entities.filter((x) => x !== e) });
  return (
    <SetSection id="correlation" title={t("ai.correlation_title")} status={status}>
      <div className="set-sub">{t("ai.correlation_duplicates")}</div>
      <Row label={t("ai.correlation_enabled")}>
        <Toggle label={t("common.enabled")} checked={value.enabled} disabled={readOnly} onChange={(v) => onChange({ enabled: v })} />
      </Row>
      {num("duplicate_window_hours", "ai.correlation_duplicate_window", 1, 168, off)}

      <div className="set-sub">{t("ai.correlation_grouping_title")}</div>
      <Row label={t("ai.correlation_grouping")} hint={t("ai.correlation_grouping_hint")}>
        <Toggle label={t("common.enabled")} checked={value.grouping} disabled={off} onChange={(v) => onChange({ grouping: v })} />
      </Row>
      <Row label={t("ai.correlation_entities")}>
        <div className="check-row">
          {ENTITIES.map((e) => (
            <label key={e} className="check"><input type="checkbox" checked={value.group_entities.includes(e)}
              // Grouping needs at least one entity: the last one cannot be unchecked.
              disabled={grouping || (value.group_entities.length === 1 && value.group_entities.includes(e))}
              onChange={(ev) => toggle(e, ev.target.checked)} /> {t(`ai.correlation_entity_${e}`)}</label>
          ))}
        </div>
      </Row>
      {num("idle_hours", "ai.correlation_idle", 1, 168, grouping, "ai.correlation_idle_hint")}
      {num("max_age_days", "ai.correlation_max_age", 1, 30, grouping, "ai.correlation_max_age_hint")}
      {num("host_window_hours", "ai.correlation_host_window", 1, value.idle_hours, grouping, "ai.correlation_host_window_hint")}
      {num("ip_window_hours", "ai.correlation_ip_window", 1, value.idle_hours, grouping)}
      {num("max_candidates", "ai.correlation_max_candidates", 1, 50, grouping)}
      {num("case_analyses", "ai.correlation_case_analyses", 0, 15, grouping, "ai.correlation_case_analyses_hint")}
      <Row label={t("ai.correlation_closed_case")}>
        <select className="input" disabled={grouping} value={value.closed_case}
          onChange={(e) => onChange({ closed_case: e.target.value as Correlation["closed_case"] })}>
          <option value="linked">{t("ai.correlation_closed_linked")}</option>
          <option value="reopen">{t("ai.correlation_closed_reopen")}</option>
        </select>
      </Row>

      <div className="set-sub">{t("ai.correlation_verdict_title")}</div>
      <Row label={t("ai.correlation_apply")} hint={t("ai.correlation_apply_hint")}>
        <Toggle label={t("common.enabled")} checked={value.apply_verdict_to_case} disabled={readOnly}
          onChange={(v) => onChange({ apply_verdict_to_case: v })} />
      </Row>
    </SetSection>
  );
}
