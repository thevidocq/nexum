import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { Alarm } from "../../api/types";
import type { CaseDetail } from "../cases/api";
import { formatWindow } from "../cases/name";
import { SeverityLabel } from "../../components/AlarmBits";
import { formatDateTime } from "../../i18n";

/** The alarm's properties as one bar under the header, the same on every tab: how it is being handled, then its
 *  state in the source (on a case's page: its alarms and the time window instead). Organization, platform and
 *  reference are already in the header line, so not repeated. */
export function AlarmProperties({ alarm: a, kase }: { alarm: Alarm; kase?: CaseDetail }) {
  const { t } = useTranslation();
  return (
    <section className="panel prop-bar" aria-label={t("alarm.details")}>
      <dl className="pbar-group">
        <Prop label={t("alarm.state")}>{t(`state.${a.state}`)}</Prop>
        <Prop label={t("alarm.owner")}><span className={a.owner ? "" : "unassigned"}>{a.owner?.name ?? t("alarm.unassigned")}</span></Prop>
        <Prop label={t("alarm.severity")}>
          {kase ? <SeverityLabel severity={kase.severity} />
            : <><SeverityLabel severity={a.severity} />{a.source_severity && <span className="muted"> · {a.source_severity}</span>}</>}
        </Prop>
        <Prop label={t("alarm.outcome")}>{a.outcome ? t(`outcome.${a.outcome}`) : <span className="muted">{t("alarm.outcome_pending")}</span>}</Prop>
      </dl>
      {kase ? (
        <dl className="pbar-group">
          <Prop label={t("cases.col_alarms")}>{kase.alarm_count}
            {kase.to_verify > 0 && kase.to_verify < kase.alarm_count && <span> · {t("cases.to_verify_n", { count: kase.to_verify })}</span>}
            {kase.duplicate_count > 0 && <span className="muted"> {t("cases.plus_duplicates", { count: kase.duplicate_count })}</span>}</Prop>
          <Prop label={t("cases.window")}><span className="mono prop-window">{formatWindow(kase.first_event_at, kase.last_event_at)}</span></Prop>
        </dl>
      ) : (
        <dl className="pbar-group">
          <Prop label={t("alarm.source_status")}>{a.source_status ?? "—"}</Prop>
          <Prop label={t("alarm.imported_at")}><span className="mono">{formatDateTime(a.created_at)}</span></Prop>
        </dl>
      )}
    </section>
  );
}

function Prop({ label, children }: { label: string; children: ReactNode }) {
  return <div className="prop"><dt>{label}</dt><dd>{children}</dd></div>;
}
