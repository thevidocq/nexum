import { useTranslation } from "react-i18next";
import type { AlarmListItem } from "../../api/types";
import { formatRelative } from "../../i18n";

/** In the queue, after the alarm's origin: its series (how many occurrences, the latest when). */
export function SeriesMark({ alarm: a }: { alarm: AlarmListItem }) {
  const { t } = useTranslation();
  return (
    <>
      {!!a.occurrences && (
        <><span className="sep">·</span>
          <span className="series-mark" title={t("alarms.occurrences", { count: a.occurrences })}>×{a.occurrences}</span>
          {a.last_occurrence_at && <> · {t("alarms.last_occurrence", { age: formatRelative(a.last_occurrence_at) })}</>}</>
      )}
    </>
  );
}
