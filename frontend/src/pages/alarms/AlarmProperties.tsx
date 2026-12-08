import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Alarm } from "../../api/types";
import { SeverityLabel } from "../../components/AlarmBits";
import { formatDateTime } from "../../i18n";

/** The alarm's properties as one bar under the header, the same on every tab: how it is being handled, then its
 *  state in the source. Organization, platform and reference are already in the header line, so not repeated. */
export function AlarmProperties({ alarm: a }: { alarm: Alarm }) {
  const { t } = useTranslation();
  return (
    <section className="panel prop-bar" aria-label={t("alarm.details")}>
      <dl className="pbar-group">
        <Prop label={t("alarm.state")}>{t(`state.${a.state}`)}</Prop>
        <Prop label={t("alarm.owner")}><span className={a.owner ? "" : "unassigned"}>{a.owner?.name ?? t("alarm.unassigned")}</span></Prop>
        <Prop label={t("alarm.severity")}>
          <SeverityLabel severity={a.severity} />{a.source_severity && <span className="muted"> · {a.source_severity}</span>}
        </Prop>
        <Prop label={t("alarm.outcome")}>{a.outcome ? t(`outcome.${a.outcome}`) : <span className="muted">{t("alarm.outcome_pending")}</span>}</Prop>
        {a.duplicate_of && <Prop label={t("alarm.duplicate_of")}><Link to={`/alarms/${a.duplicate_of}`}>{t("alarm.open_original")}</Link></Prop>}
      </dl>
      <dl className="pbar-group">
        <Prop label={t("alarm.source_status")}>{a.source_status ?? "—"}</Prop>
        <Prop label={t("alarm.imported_at")}><span className="mono">{formatDateTime(a.created_at)}</span></Prop>
      </dl>
    </section>
  );
}

function Prop({ label, children }: { label: string; children: ReactNode }) {
  return <div className="prop"><dt>{label}</dt><dd>{children}</dd></div>;
}
