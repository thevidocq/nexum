import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { AlarmState, Severity } from "../../../api/types";
import { SeverityLabel } from "../../../components/AlarmBits";
import { formatDateTime } from "../../../i18n";

/** An alarm the step found; `id` and the value as written there are missing in older steps. */
export interface RelatedItem {
  id?: string;
  reference: string | null;
  title: string;
  severity: Severity;
  state: AlarmState;
  first_event_at?: string;
  matched_value?: string;
}

/** A correlation: the value the agent looked for in the organization's other alarms, and those it found (or none). */
export function RelatedStep({ value, days, items }: { value: string; days?: number; items: RelatedItem[] }) {
  const { t } = useTranslation();
  // Older steps (no `days`) compared the name letter by letter: finding none there does not mean there were none.
  if (items.length === 0) return <div className="muted">{t(days ? "investigation.related_none" : "investigation.related_none_exact", { value, days })}</div>;
  return (
    <>
      <div className="step-label">{t("investigation.related_found", { value, days: days ?? 30 })}</div>
      <ul className="related-found">
        {items.map((a, i) => (
          <li key={a.id ?? i}>
            <SeverityLabel severity={a.severity} />
            {a.id ? <Link to={`/alarms/${a.id}`}>{a.reference && <span className="mono">{a.reference}</span>} {a.title}</Link>
              : <span>{a.reference && <span className="mono">{a.reference}</span>} {a.title}</span>}
            <span className="muted">{[t(`state.${a.state}`), a.first_event_at && formatDateTime(a.first_event_at),
              a.matched_value && a.matched_value.toLowerCase() !== value.trim().toLowerCase() && a.matched_value].filter(Boolean).join(" · ")}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
