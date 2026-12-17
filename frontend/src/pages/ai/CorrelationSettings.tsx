import { useTranslation } from "react-i18next";
import type { AiValues } from "../../api/types";
import { Check } from "./SettingsParts";
import { onInt } from "./intInput";

type Correlation = AiValues["correlation"];
const ENTITIES: Correlation["group_entities"] = ["account", "host", "ip", "mailbox"];

/** Settings › AI analysis › Duplicates and cases: duplicates, grouping into cases at arrival (entities, times on the
 *  event time, caps, closed cases) and the case verdict (docs/DESIGN.md, *Cases: grouped at arrival*). */
export function CorrelationSettings({ value, readOnly, onChange }: {
  value: Correlation; readOnly: boolean; onChange: (patch: Partial<Correlation>) => void;
}) {
  const { t } = useTranslation();
  const off = readOnly || !value.enabled;
  const grouping = off || !value.grouping;
  const num = (key: keyof Correlation, label: string, min: number, max: number, disabled: boolean, hint?: string) => (
    <label className="field"><span>{t(label)}</span>
      <input className="input mono" type="number" step={1} min={min} max={max} disabled={disabled}
        value={value[key] as number} onChange={(e) => onInt(e, (n) => onChange({ [key]: n }))} />
      {hint && <span className="hint">{t(hint)}</span>}</label>
  );
  const toggle = (e: Correlation["group_entities"][number], on: boolean) =>
    onChange({ group_entities: on ? [...value.group_entities, e] : value.group_entities.filter((x) => x !== e) });
  return (
    <>
      <div className="settings-sub first">{t("ai.correlation_duplicates")}</div>
      <Check label={t("ai.correlation_enabled")} checked={value.enabled} disabled={readOnly}
        onChange={(v) => onChange({ enabled: v })} />
      <div className="grid-3">{num("duplicate_window_hours", "ai.correlation_duplicate_window", 1, 168, off)}</div>

      <div className="settings-sub">{t("ai.correlation_grouping_title")}</div>
      <Check label={t("ai.correlation_grouping")} hint={t("ai.correlation_grouping_hint")} checked={value.grouping}
        disabled={off} onChange={(v) => onChange({ grouping: v })} />
      <div className="field"><span>{t("ai.correlation_entities")}</span>
        <div className="check-row">
          {ENTITIES.map((e) => (
            <label key={e} className="check"><input type="checkbox" checked={value.group_entities.includes(e)}
              // Grouping needs at least one entity: the last one cannot be unchecked.
              disabled={grouping || (value.group_entities.length === 1 && value.group_entities.includes(e))}
              onChange={(ev) => toggle(e, ev.target.checked)} /> {t(`ai.correlation_entity_${e}`)}</label>
          ))}
        </div></div>
      <div className="grid-3">
        {num("idle_hours", "ai.correlation_idle", 1, 168, grouping, "ai.correlation_idle_hint")}
        {num("max_age_days", "ai.correlation_max_age", 1, 30, grouping, "ai.correlation_max_age_hint")}
        {num("ip_window_hours", "ai.correlation_ip_window", 1, value.idle_hours, grouping)}
      </div>
      <div className="grid-3">
        {num("max_alarms", "ai.correlation_max_alarms", 2, 200, grouping)}
        {num("hub_threshold", "ai.correlation_hub", 2, 100, off, "ai.correlation_hub_hint")}
        {num("max_candidates", "ai.correlation_max_candidates", 1, 50, grouping)}
      </div>
      <div className="grid-3">
        <label className="field"><span>{t("ai.correlation_closed_case")}</span>
          <select className="input" disabled={grouping} value={value.closed_case}
            onChange={(e) => onChange({ closed_case: e.target.value as Correlation["closed_case"] })}>
            <option value="linked">{t("ai.correlation_closed_linked")}</option>
            <option value="reopen">{t("ai.correlation_closed_reopen")}</option>
          </select></label>
      </div>

      <div className="settings-sub">{t("ai.correlation_verdict_title")}</div>
      <Check label={t("ai.correlation_apply")} hint={t("ai.correlation_apply_hint")} checked={value.apply_verdict_to_case}
        disabled={readOnly} onChange={(v) => onChange({ apply_verdict_to_case: v })} />
    </>
  );
}
