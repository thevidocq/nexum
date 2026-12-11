import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../../api/client";
import type { Alarm } from "../../../api/types";

/** The band of an occurrence, in place of the AI band: it has no investigation of its own; it follows the one of the
 *  first alarm of its series, whose state (and verdict, when there is one) it shows, with the way there. */
export function SeriesBand({ alarm }: { alarm: Alarm }) {
  const { t } = useTranslation();
  const first = alarm.duplicate!;
  const q = useQuery({ queryKey: ["alarm", first.id], queryFn: () => api.get<Alarm>(`/api/v1/alarms/${first.id}`) });
  const o = q.data;
  const inv = o?.investigation;
  const verdict = inv?.status === "succeeded" && inv.outcome ? t(`outcome.${inv.outcome}`) : null;
  return (
    <section className="vband">
      <div className="vband-top">
        <div className="vband-main">
          <div className="vband-label">{t("investigation.occurrence_title", { ref: first.ref ?? "—" })}</div>
          <div>{o ? t("investigation.occurrence_follows", { state: t(`state.${o.state}`) }) : t("common.loading")}
            {verdict && <span className="muted"> {t("investigation.verdict_title")}: {verdict}.</span>}</div>
        </div>
        <div className="vband-actions">
          <Link className="btn" to={`/alarms/${first.id}?occurrence=${alarm.id}`}>{t("alarm.open_series")}</Link>
        </div>
      </div>
    </section>
  );
}
