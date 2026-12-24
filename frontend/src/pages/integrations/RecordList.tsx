import { useTranslation } from "react-i18next";
import { Icon } from "../../components/Icon";
import type { LookupRecord } from "./api";
import { fieldName, fieldValue } from "./words";

/** Records read from an integration (tickets, devices, alerts, users): id, title, the product's link, fields and
 *  long text. Shown in *Try a lookup* and in the investigation trace. */
export function RecordList({ records }: { records: LookupRecord[] }) {
  const { t } = useTranslation();
  if (records.length === 0) return null;
  return (
    <div className="records">
      {records.map((r) => (
        <div key={`${r.kind}:${r.id}`} className="record">
          <div className="record-head">
            <strong className="mono">{r.id}</strong>
            {r.title && r.title !== r.id && <span>{fieldValue(r.title, t)}</span>}
            {r.url && <a href={r.url} target="_blank" rel="noopener noreferrer nofollow">{t("integrations.open")} <Icon name="external" size={12} /></a>}
          </div>
          {Object.keys(r.fields).length > 0 && (
            <dl className="record-fields">
              {Object.entries(r.fields).map(([k, v]) => <div key={k}><dt>{fieldName(k, t)}</dt><dd>{fieldValue(v, t)}</dd></div>)}
            </dl>
          )}
          {r.text && <pre className="record-text">{r.text}</pre>}
          {Object.keys(r.links).length > 0 && (
            <div className="hint">{Object.entries(r.links).map(([k, u]) => (
              <a key={k} href={u} target="_blank" rel="noopener noreferrer nofollow" style={{ marginRight: 12 }}>{k}</a>))}</div>
          )}
        </div>
      ))}
    </div>
  );
}
