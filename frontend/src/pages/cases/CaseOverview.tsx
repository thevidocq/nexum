import { Fragment, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { Investigation } from "../../api/types";
import { formatDateTime } from "../../i18n";
import { isBusy, standingRun } from "../alarms/investigation/steps";
import { type CaseDetail, tacticLabel } from "./api";
import { CaseTimeline } from "./CaseTimeline";
import { CaseEntityTree } from "./CaseEntityTree";
import { formatSpan } from "./name";

/** A case at a glance: tactics in time order, window, products, then its entities. Its alarms are here once decided or with no verdict: until then the verdict has them, with what it says. While the case is investigated each one says where its analysis is. */
export function CaseOverview({ kase, canWrite, runs }: {
  kase: CaseDetail; canWrite: boolean; runs?: Investigation[];
}) {
  const { t } = useTranslation();
  const latest = runs && standingRun(runs);
  const deciding = !!latest?.result?.verdict && ["awaiting", "needs_analyst"].includes(latest.review_state ?? "");
  const going = { analyses: latest?.analyses ?? [], busy: !!latest && isBusy(latest) };
  const span = formatSpan(kase.first_event_at, kase.last_event_at);
  return (
    <section className="panel overview-card">
      <div className="pgroup">
        <h3 className="pgroup-h">{t("cases.summary")}</h3>
        <div className="kv-rows facts">
          <Row label={t("cases.tactics")}>
            {kase.tactics.length ? <span className="chips">{kase.tactics.map((x, i) => (
              <Fragment key={x}>{i > 0 && <span className="muted"> → </span>}<span className="chip mono">{tacticLabel(x)}</span></Fragment>
            ))}</span> : "—"}
          </Row>
          <Row label={t("alarm.event_window")}>
            <span className="mono">{formatDateTime(kase.first_event_at)} → {formatDateTime(kase.last_event_at)}</span>
            {span && <span className="muted"> · {span}</span>}
          </Row>
          {kase.products.length > 0 && <Row label={t("alarm.products")}>{kase.products.join(", ")}</Row>}
        </div>
      </div>
      {!deciding && <CaseTimeline kase={kase} canWrite={canWrite} going={going} />}
      <CaseEntityTree kase={kase} />
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className="kv-row"><span className="k">{label}</span><span className="v">{children}</span></div>;
}
