import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { JournalEntry } from "../../api/types";
import { formatDateTime } from "../../i18n";

const SHOWN = 5;

/** The latest journal entries beside the alarm; the full journal is one click away. */
export function RecentActivity({ alarmId, onOpen }: { alarmId: string; onOpen: () => void }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["journal", alarmId], queryFn: () => api.get<JournalEntry[]>(`/api/v1/alarms/${alarmId}/journal`) });
  const entries = q.data?.slice(0, SHOWN) ?? [];
  return (
    <section className="panel">
      <div className="panel-head">{t("alarm.recent_activity")}
        <span className="ph-right"><button type="button" className="link-btn" onClick={onOpen}>{t("alarm.open_journal")}</button></span>
      </div>
      {q.data && !q.data.length && <div className="panel-body muted">{t("journal.empty")}</div>}
      {entries.length > 0 && (
        <ol className="activity">
          {entries.map((e) => (
            <li key={e.id}>
              <div className="activity-meta">
                <span className="who">{e.author_label.startsWith("connector:") ? e.author_label.slice(10) : e.author_label}</span>
                <time dateTime={e.created_at}>{formatDateTime(e.created_at)}</time>
              </div>
              <div className="activity-body">{t(`journal.type_${e.type}`)}{e.body ? `: ${e.body}` : ""}</div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
