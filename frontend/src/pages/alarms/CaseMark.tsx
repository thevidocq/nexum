import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { AlarmListItem } from "../../api/types";

/** In the queue, after the alarm's origin: the duplicate it is (closed with the approval of the alarm it repeats),
 *  or the case it belongs to. A link that does not open the row. */
export function CaseMark({ alarm: a }: { alarm: AlarmListItem }) {
  const { t } = useTranslation();
  const stop = (e: React.MouseEvent) => e.stopPropagation();
  if (a.duplicate) {
    return <><span className="sep">·</span>{t("alarms.duplicate_of")}{" "}
      <Link className="mono mark-link" to={`/alarms/${a.duplicate.id}`} onClick={stop}>{a.duplicate.ref ?? "—"}</Link></>;
  }
  if (a.case) {
    return <><span className="sep">·</span>{t("alarms.in_case")}{" "}
      <Link className="mono mark-link" to={`/cases/${a.case.id}`} onClick={stop}>{a.case.ref}</Link></>;
  }
  return null;
}
