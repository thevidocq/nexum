import type { ReactNode } from "react";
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
