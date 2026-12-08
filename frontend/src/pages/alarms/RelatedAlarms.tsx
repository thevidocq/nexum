import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { RelatedAlarms as Related } from "../../api/types";
import { formatDateTime } from "../../i18n";

const SHOWN = 3;

/** The footer of the overview: alarms of the same organization sharing an entity with this one, drawn as a small
 *  tree from the current alarm. Deliberately quiet: a detail to look at when useful. */
export function RelatedAlarms({ alarmId, reference }: { alarmId: string; reference: string | null }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["alarm-related", alarmId],
    queryFn: () => api.get<Related>(`/api/v1/alarms/${alarmId}/related?limit=${SHOWN}`) });
  if (!q.data || q.data.total === 0) return null;
  const { total, days, items } = q.data;
  const more = total - items.length;
  const queue = `/alarms?${new URLSearchParams({ view: "all", related_to: alarmId, related_ref: reference ?? "" })}`;
  return (
    <footer className="related">
      <h2 className="related-h">{t("related.title")} <span>· {total} · {t("related.window", { count: days })}</span></h2>
      <div className="related-tree" role="list">
        <div className="related-row head">
          <span className="related-root" aria-hidden="true" />
          <span className="related-cells">
            <span />
            <span><span className="mono current">{reference ?? ""}</span> {t("related.current")}</span>
            <span>{t("related.date")}</span><span>{t("related.shared")}</span><span>{t("alarm.state")}</span>
          </span>
        </div>
        {items.map((r, i) => (
          <Link key={r.id} to={`/alarms/${r.id}`} className="related-row" role="listitem">
            <span className={`related-branch${i === items.length - 1 && more <= 0 ? " last" : ""}`} aria-hidden="true" />
            <span className="related-cells">
              <span className={`sq ${r.severity}`} role="img" aria-label={t(`severity.${r.severity}`)} />
              <span className="related-title" title={r.title}>{r.title}</span>
              <span className="mono">{formatDateTime(r.created_at)}</span>
              <span>{r.shared.map((s) => t(`entity.${s}`, { defaultValue: s })).join(", ")}</span>
              <span>{t(`state.${r.state}`)}{r.outcome && ` · ${t(`outcome.${r.outcome}`)}`}</span>
            </span>
          </Link>
        ))}
        {more > 0 && (
          <Link to={queue} className="related-row">
            <span className="related-branch last" aria-hidden="true" />
            <span className="related-more">{t("related.more", { count: more })}</span>
          </Link>
        )}
      </div>
    </footer>
  );
}
