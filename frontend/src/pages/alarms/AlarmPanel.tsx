import { useState } from "react";
import { useTranslation } from "react-i18next";
import { copyText } from "../../components/clipboard";
import type { Alarm, AlarmEntity } from "../../api/types";
import { useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { formatDateTime } from "../../i18n";

const ENTITIES_SHOWN = 12;
const LONG_DESCRIPTION = 600;

/** What the source reported, in one panel: the description with the detection facts under it, then the entities. */
export function AlarmPanel({ alarm, onOpenRaw }: { alarm: Alarm; onOpenRaw: () => void }) {
  const { t } = useTranslation();
  return (
    <section className="panel">
      <div className="panel-head">{t("alarm.panel_alarm")}
        <span className="ph-right"><button type="button" className="link-btn" onClick={onOpenRaw}>{t("alarm.tab_raw")}</button></span>
      </div>
      <div className="pgroup">
        <h3 className="pgroup-h">{t("alarm.description")}</h3>
        <Description text={alarm.description} />
        <Facts alarm={alarm} />
      </div>
      <div className="pgroup">
        <h3 className="pgroup-h">{t("alarm.involved_entities")}<span>{alarm.entities.length}</span></h3>
        <Entities entities={alarm.entities} />
      </div>
    </section>
  );
}

function Description({ text }: { text: string | null }) {
  const { t } = useTranslation();
  const [all, setAll] = useState(false);
  if (!text) return <p className="muted">{t("alarm.no_description")}</p>;
  const long = text.length > LONG_DESCRIPTION;
  return (
    <>
      <p className={`ov-lead${long && !all ? " clamp" : ""}`}>{text}</p>
      {long && <button type="button" className="link-btn small-link" onClick={() => setAll(!all)}>{t(all ? "common.show_less" : "common.show_all")}</button>}
    </>
  );
}

/** Rule, products, MITRE and event window: one quiet line under the description. */
function Facts({ alarm }: { alarm: Alarm }) {
  const { t } = useTranslation();
  const mitre = [...alarm.mitre_tactics, ...alarm.mitre_techniques];
  const facts: [string, string, boolean][] = [];
  if (alarm.rule_name) facts.push([t("alarm.rule"), alarm.rule_name, false]);
  if (alarm.products.length) facts.push([t("alarm.products"), alarm.products.join(", "), false]);
  if (mitre.length) facts.push([t("alarm.mitre_short"), mitre.join(" · "), true]);
  if (alarm.first_event_at) {
    const last = alarm.last_event_at && alarm.last_event_at !== alarm.first_event_at ? ` → ${formatDateTime(alarm.last_event_at)}` : "";
    facts.push([t("alarm.interval"), formatDateTime(alarm.first_event_at) + last, true]);
  }
  if (!facts.length) return null;
  return (
    <dl className="facts">
      {facts.map(([k, v, mono]) => (
        <div key={k}><dt>{k}</dt><dd className={mono ? "mono" : ""}>{v}</dd></div>
      ))}
    </dl>
  );
}

/** One row per entity: type, value (copyable), what the source said about it. */
function Entities({ entities }: { entities: AlarmEntity[] }) {
  const { t } = useTranslation();
  const [all, setAll] = useState(false);
  if (!entities.length) return <p className="muted">{t("alarm.no_entities")}</p>;
  const shown = all ? entities : entities.slice(0, ENTITIES_SHOWN);
  return (
    <>
      <div className="kv-rows">
        {shown.map((e, i) => {
          const details = entityDetails(e, t);
          return (
            <div key={i} className="kv-row entity-row">
              <span className="k">{t(`entity.${e.type}`, { defaultValue: e.type })}</span>
              <span className="entity-value"><span className="mono" title={e.value}>{e.value}</span><CopyButton value={e.value} /></span>
              <span className="muted entity-details" title={details}>{details}</span>
            </div>
          );
        })}
      </div>
      {entities.length > ENTITIES_SHOWN && (
        <button type="button" className="link-btn small-link" onClick={() => setAll(!all)}>
          {all ? t("common.show_less") : t("alarm.show_all_entities", { count: entities.length })}
        </button>
      )}
    </>
  );
}

function CopyButton({ value }: { value: string }) {
  const { t } = useTranslation();
  const toast = useToast();
  const copy = () => {
    void copyText(value).then((ok) => (ok ? toast.success(t("common.copied")) : toast.failure(t("common.copy_failed"))));
  };
  return (
    <button type="button" className="icon-btn copy-btn" aria-label={t("common.copy")} title={t("common.copy")} onClick={copy}>
      <Icon name="copy" size={14} />
    </button>
  );
}

/** An entity's source details in words: known fields translated ("Display name: Laura Bianchi"), others with
 *  their name made readable; values equal to the entity itself, empty ones and the source's kind are left out. */
function entityDetails(e: { value: string; details?: Record<string, unknown> | null }, t: (k: string, o?: Record<string, unknown>) => string): string {
  if (!e.details) return "";
  const same = e.value.trim().toLowerCase();
  return Object.entries(e.details)
    .filter(([k, v]) => k !== "kind" && v !== null && v !== "" && typeof v !== "object" && String(v).trim().toLowerCase() !== same)
    .map(([k, v]) => {
      const readable = k.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/_/g, " ").toLowerCase();
      return `${t(`entity_fields.${k}`, { defaultValue: readable.charAt(0).toUpperCase() + readable.slice(1) })}: ${String(v)}`;
    })
    .join(" · ");
}
