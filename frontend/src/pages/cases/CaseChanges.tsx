import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Investigation } from "../../api/types";
import { formatDateTime } from "../../i18n";
import { changesOf, type Changed } from "./changes";
import type { CaseDetail } from "./api";

/** Under the summary of a case analysed again: what this verdict says that the one before did not. */
export function CaseChanges({ kase, before, now }: { kase: CaseDetail; before: Investigation; now: Investigation }) {
  const { t } = useTranslation();
  const c = changesOf(before, now, (id) => { const a = kase.alarms.find((x) => x.id === id); return a && (a.ref ?? a.title); },
    (id) => kase.alarms.some((x) => x.id === id));
  const outcome = (o: string | null) => (o ? t(`outcome.${o}`) : t("investigation.undetermined"));
  const alarms = (list: Changed[]) => list.map((a) => {
    const why = [a.unproven && t("cases.link_unproven"), a.reason].filter(Boolean).join(": ");
    return <div key={a.id}><Link className="mono" to={`/alarms/${a.id}`}>{a.name}</Link>{why && <span className="muted"> · {why}</span>}</div>;
  });
  const rows: [string, ReactNode][] = [
    ...(c.main ? [[t("cases.main_threat"), `${c.main[0]} → ${c.main[1]}`] as [string, ReactNode]] : []),
    ...(c.added.length ? [[t("cases.changes_added"), alarms(c.added)] as [string, ReactNode]] : []),
    ...(c.removed.length ? [[t("cases.changes_removed"), alarms(c.removed)] as [string, ReactNode]] : []),
    ...(c.outcome ? [[t("cases.changes_outcome"), `${outcome(c.outcome[0])} → ${outcome(c.outcome[1])}`] as [string, ReactNode]] : []),
    ...(c.severity ? [[t("investigation.kv_severity"), `${t(`severity.${c.severity[0]}`)} → ${t(`severity.${c.severity[1]}`)}`] as [string, ReactNode]] : []),
  ];
  return (
    <div className="case-changes">
      <h3 className="pgroup-h">{t("cases.changes_title")} <span>{before.finished_at && formatDateTime(before.finished_at)}</span></h3>
      {rows.length === 0 ? <p className="muted">{t("cases.changes_none")}</p>
        : <dl>{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
    </div>
  );
}
