import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { AlarmRef } from "../../api/types";
import { formatDateTime } from "../../i18n";

/** A short list under an open guardrail, or what to say when it is empty. */
export function List({ title, empty, children }: { title: string; empty: string; children?: ReactNode[] }) {
  return <section className="g-list"><h3>{title}</h3>{children?.length ? children : <p className="g-note">{empty}</p>}</section>;
}

export function AlarmLine({ alarm, detail }: { alarm: AlarmRef; detail?: string }) {
  return (
    <div className="g-line"><Link to={`/alarms/${alarm.alarm_id}`}>{alarm.ref ?? "—"}</Link><span title={alarm.title}>{alarm.title}</span>
      <span className="g-meta" title={detail || undefined}>{[detail, formatDateTime(alarm.at)].filter(Boolean).join(" · ")}</span></div>
  );
}

/** What is being edited was changed by someone else meanwhile. */
export function Stale({ onReload }: { onReload: () => void }) {
  const { t } = useTranslation();
  return <div className="alert info g-stale" role="alert"><div>{t("guardrails.stale")}{" "}
    <button type="button" className="link-btn" onClick={onReload}>{t("guardrails.reload")}</button></div></div>;
}
