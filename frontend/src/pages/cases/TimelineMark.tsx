import { useTranslation } from "react-i18next";
import { Icon } from "../../components/Icon";

/** What a line of a case's timeline is: an alarm or the case itself. The severity is written before the alarm's name. */
export function TimelineMark({ kase }: { kase?: boolean }) {
  const { t } = useTranslation();
  const label = t(kase ? "investigation.kv_case" : "analysis.party_alarm");
  return <span className={kase ? "tline-mark case" : "tline-mark"} role="img" aria-label={label} title={label}><Icon name={kase ? "layers" : "bell"} size={15} /></span>;
}
