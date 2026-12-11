import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { AlarmListItem } from "../../api/types";
import { formatRelative } from "../../i18n";

/** In the queue, after the alarm's origin: its series (how many occurrences, the latest when) and the case it
 *  belongs to. The case is a link that does not open the row. */
export function CaseMark({ alarm: a }: { alarm: AlarmListItem }) {
  const { t } = useTranslation();
  const stop = (e: React.MouseEvent) => e.stopPropagation();
  return (
    <>
      {!!a.occurrences && (
        <><span className="sep">·</span>
          <span className="series-mark" title={t("alarms.occurrences", { count: a.occurrences })}>×{a.occurrences}</span>
          {a.last_occurrence_at && <> · {t("alarms.last_occurrence", { age: formatRelative(a.last_occurrence_at) })}</>}</>
      )}
      {a.case && (
        <><span className="sep">·</span>{t("alarms.in_case")}{" "}
          <Link className="mono mark-link" to={`/cases/${a.case.id}`} onClick={stop}>{a.case.ref}</Link></>
      )}
    </>
  );
}
