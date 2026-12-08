import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Alarm } from "../../api/types";
import { SeverityLabel } from "../../components/AlarmBits";
import { formatDateTime } from "../../i18n";

/** The alarm's properties beside the content: how it is being handled, and where it comes from. */
export function DetailsPanel({ alarm: a }: { alarm: Alarm }) {
  const { t } = useTranslation();
  return (
    <section className="panel">
      <div className="panel-head">{t("alarm.details")}</div>
      <div className="pgroup compact">
        <h3 className="pgroup-h">{t("alarm.management")}</h3>
        <div className="kv-rows side">
          <Row label={t("alarm.state")}>{t(`state.${a.state}`)}</Row>
          <Row label={t("alarm.owner")}><span className={a.owner ? "" : "unassigned"}>{a.owner?.name ?? t("alarm.unassigned")}</span></Row>
          <Row label={t("alarm.severity")}>
            <SeverityLabel severity={a.severity} />{a.source_severity && <span className="muted"> · {a.source_severity}</span>}
          </Row>
          <Row label={t("alarm.outcome")}>{a.outcome ? t(`outcome.${a.outcome}`) : <span className="muted">{t("alarm.outcome_pending")}</span>}</Row>
          {a.duplicate_of && <Row label={t("alarm.duplicate_of")}><Link to={`/alarms/${a.duplicate_of}`}>{t("alarm.open_original")}</Link></Row>}
        </div>
      </div>
      <div className="pgroup compact">
        <h3 className="pgroup-h">{t("alarm.source")}</h3>
        <div className="kv-rows side">
          <Row label={t("alarm.organization")}>{a.organization.name}</Row>
          <Row label={t("alarm.connector")}>{a.connector.name}</Row>
          <Row label={t("alarm.reference")}><span className="mono">{a.external_ref ?? "—"}</span></Row>
          <Row label={t("alarm.source_status")}>{a.source_status ?? "—"}</Row>
          <Row label={t("alarm.imported_at")}><span className="mono">{formatDateTime(a.created_at)}</span></Row>
        </div>
      </div>
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className="kv-row"><span className="k">{label}</span><span className="v">{children}</span></div>;
}
