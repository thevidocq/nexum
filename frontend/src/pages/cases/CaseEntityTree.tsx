import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { SeverityLabel } from "../../components/AlarmBits";
import { Tree, TreeNode } from "../../components/Tree";
import type { CaseDetail } from "./api";
import { groupBy } from "./chain";
import { formatDateTime } from "../../i18n";

/** The entities of the case's alarms as a tree: type › entity › the alarms it is in, in time order (one that is only in
 *  duplicates: those). */
export function CaseEntityTree({ kase }: { kase: CaseDetail }) {
  const { t } = useTranslation();
  const ordered = [...kase.alarms].sort((a, b) => Date.parse(a.first_event_at) - Date.parse(b.first_event_at));
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("alarm.involved_entities")}<span>{kase.entities.length}</span>
        {kase.entities.length > 0 && <Link className="analysis-link relations-link" to={`/cases/${kase.id}/relations`}>{t("relations.show")}</Link>}</h3>
      <Tree>
        {[...groupBy(kase.entities, (e) => e.type)].map(([type, list], i) => {
          const label = t(`entity.${type}`, { defaultValue: type });
          return (
            <TreeNode key={type} name={label} open={i === 0} className="top" row={<>
              <span className="tree-name strong">{label}</span><span className="tree-count">{list.length}</span></>}>
              {list.map((e) => {
                const ids = new Set(e.alarms.length ? e.alarms : e.duplicates);
                const alarms = ordered.filter((a) => ids.has(a.id));
                return (
                  <TreeNode key={e.value} name={e.value} row={<><span className="tree-name mono" title={e.value}>{e.value}</span>
                    <span className="tree-count">{t(e.alarms.length ? "cases.alarms_n" : "cases.duplicates_n", { count: ids.size })}</span></>}>
                    {alarms.length > 0 && alarms.map((a) => (
                      <TreeNode key={a.id} name={a.title} row={<><SeverityLabel severity={a.severity} />
                        <Link className="mono tree-id" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link>
                        <Link className="tree-name" to={`/alarms/${a.id}`} title={a.title}>{a.title}</Link>
                        <span className="tree-time">{formatDateTime(a.first_event_at)}</span></>} />
                    ))}
                  </TreeNode>
                );
              })}
            </TreeNode>
          );
        })}
      </Tree>
    </div>
  );
}
