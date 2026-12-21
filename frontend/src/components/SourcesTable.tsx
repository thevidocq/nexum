import { useTranslation } from "react-i18next";
import type { Connector } from "../api/types";
import { formatDateTime, formatRelative } from "../i18n";
import { health } from "../pages/connectors/health";
import { HealthLabel } from "./AlarmBits";

/** Sources (connectors) with their health: the organization's Sources tab and System status.
 *  A row opens the source when `onOpen` is given; otherwise the table is read only. */
export function SourcesTable({ sources, onOpen, groupByOrganization = false }: {
  sources: Connector[];
  onOpen?: (c: Connector) => void;
  groupByOrganization?: boolean;
}) {
  const { t } = useTranslation();
  const groups = groupByOrganization
    ? [...new Map(sources.map((c) => [c.organization.id, c.organization.name])).entries()]
      .sort((a, b) => a[1].localeCompare(b[1]))
      .map(([id, name]) => ({ id, name, items: sources.filter((c) => c.organization.id === id) }))
    : [{ id: "", name: "", items: sources }];
  const error = (c: Connector) =>
    c.state?.last_error_code && health(c) !== "healthy" && health(c) !== "disabled"
      ? t(`errors.${c.state.last_error_code}`, { defaultValue: c.state.last_error_code })
      : "—";

  return (
    <div className="table-wrap">
      <table className="tbl" style={{ minWidth: 760 }}>
        <thead>
          <tr>
            <th>{t("sources.name")}</th><th>{t("sources.type")}</th><th>{t("sources.state")}</th>
            <th>{t("sources.last_poll")}</th><th style={{ textAlign: "right" }}>{t("sources.alarms_24h")}</th>
            <th>{t("sources.last_error")}</th>
          </tr>
        </thead>
        <tbody>
          {groups.map((g) => [
            groupByOrganization && (
              <tr key={`g-${g.id}`} className="group-row"><td colSpan={6}>{g.name}</td></tr>
            ),
            ...g.items.map((c) => (
              <tr key={c.id} className={onOpen ? "clickable" : undefined} onClick={onOpen ? () => onOpen(c) : undefined}>
                <td style={{ fontWeight: 500 }}>
                  {onOpen ? <button type="button" className="cell-link" onClick={(e) => { e.stopPropagation(); onOpen(c); }}>{c.name}</button> : c.name}
                </td>
                <td className="muted">{t(`connector_types.${c.type}`, { defaultValue: c.type })}{c.simulated && ` · ${t("common.simulated")}`}</td>
                <td><HealthLabel health={health(c)} /></td>
                <td className="mono muted" title={formatDateTime(c.state?.last_success_at)}>{formatRelative(c.state?.last_success_at)}</td>
                <td className="mono" style={{ textAlign: "right" }}>{c.alarms_24h}</td>
                <td className="muted" style={{ maxWidth: 420, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                  title={c.state?.last_error_message ?? undefined}>{error(c)}</td>
              </tr>
            )),
          ])}
        </tbody>
      </table>
      {sources.length === 0 && <div className="empty">{t("sources.empty")}</div>}
    </div>
  );
}

/** Counts per health state, for a summary row. */
export function sourceCounts(sources: Connector[]) {
  const n = (h: string) => sources.filter((c) => health(c) === h).length;
  // Switched-off sources are not counted (they are not expected to run).
  return { total: sources.filter((c) => health(c) !== "disabled").length, healthy: n("healthy"), degraded: n("degraded"), failing: n("failing"),
    alarms: sources.reduce((s, c) => s + c.alarms_24h, 0) };
}
