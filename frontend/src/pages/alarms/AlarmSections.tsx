import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { copyText } from "../../components/clipboard";
import type { Alarm, AlarmEntity } from "../../api/types";
import { useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { formatDateTime } from "../../i18n";

const ENTITIES_SHOWN = 12;
const LONG_DESCRIPTION = 600;

/** What happened: the description, then the detection facts as rows (rule, products, MITRE, event window). */
export function DetectionSection({ alarm, onOpenRaw }: { alarm: Alarm; onOpenRaw: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("alarm.detection")}
        <button type="button" className="link-btn" onClick={onOpenRaw}>{t("alarm.tab_raw")}</button>
      </h3>
      <Description text={alarm.description} />
      <Facts alarm={alarm} />
    </div>
  );
}

/** Who or what is involved: one row per entity. Its relations: those of its case, when it is in one, else its own. */
export function EntitiesSection({ alarm }: { alarm: Alarm }) {
  const { t } = useTranslation();
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("alarm.involved_entities")}<span>{alarm.entities.length}</span>
        {alarm.entities.length > 0 && <Link className="analysis-link relations-link"
          to={alarm.case ? `/cases/${alarm.case.id}/relations?alarm=${alarm.id}` : `/alarms/${alarm.id}/relations`}>{t("relations.show")}</Link>}</h3>
      <Entities entities={alarm.entities} />
    </div>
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

/** Rule, products, MITRE tactics and techniques, event window: one row each, only when known. */
function Facts({ alarm }: { alarm: Alarm }) {
  const { t } = useTranslation();
  const rows: [string, ReactNode][] = [];
  if (alarm.rule_name) rows.push([t("alarm.rule"), alarm.rule_name]);
  if (alarm.products.length) rows.push([t("alarm.products"), alarm.products.join(", ")]);
  if (alarm.mitre_tactics.length) rows.push([t("alarm.mitre_tactics"), <Chips items={alarm.mitre_tactics} />]);
  if (alarm.mitre_techniques.length) rows.push([t("alarm.mitre_techniques"), <Chips items={alarm.mitre_techniques} />]);
  if (alarm.first_event_at) {
    const last = alarm.last_event_at && alarm.last_event_at !== alarm.first_event_at ? ` → ${formatDateTime(alarm.last_event_at)}` : "";
    rows.push([t("alarm.event_window"), <span className="mono">{formatDateTime(alarm.first_event_at) + last}</span>]);
  }
  if (!rows.length) return null;
  return (
    <div className="kv-rows facts">
      {rows.map(([k, v]) => <div key={k} className="kv-row"><span className="k">{k}</span><span className="v">{v}</span></div>)}
    </div>
  );
}

function Chips({ items }: { items: string[] }) {
  return <span className="chips">{items.map((x) => <span key={x} className="chip mono">{x}</span>)}</span>;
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

/** The occurrences of the alarm's series: when each came, its reference (a link to the source), its state. The one
 *  in `highlight` (opened from its own page) is marked. */
export function SeriesSection({ alarm, highlight }: { alarm: Alarm; highlight?: string | null }) {
  const { t } = useTranslation();
  if (!alarm.series.length) return null;
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("alarm.series_title")}<span>{alarm.series.length}</span></h3>
      <p className="muted series-hint">{t("alarm.series_hint")}</p>
      <div className="kv-rows series-rows">
        <div className="kv-row"><span className="k mono">{formatDateTime(alarm.created_at)}</span>
          <span className="v"><span className="mono">{alarm.external_ref ?? "—"}</span> <span className="muted">· {t("alarm.series_first")}</span></span></div>
        {alarm.series.map((o) => (
          <div key={o.id} className={`kv-row${o.id === highlight ? " hl" : ""}`}>
            <span className="k mono">{formatDateTime(o.created_at)}</span>
            <span className="v">
              <Link className="mono" to={`/alarms/${o.id}`}>{o.ref ?? "—"}</Link>
              {o.external_url && <> · <a href={o.external_url} target="_blank" rel="noopener noreferrer">{t("alarm.open_in_source")}</a></>}
              <span className="muted"> · {t(`state.${o.state}`)}</span>
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
