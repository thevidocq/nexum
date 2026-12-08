import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { JournalEntry } from "../../api/types";
import i18n, { formatDateTime, formatTime } from "../../i18n";

const SHOWN = 5;

/** Today: the time; earlier: day and month. Short enough for the narrow column. */
function when(iso: string): string {
  const d = new Date(iso);
  if (d.toDateString() === new Date().toDateString()) return formatTime(iso);
  return new Intl.DateTimeFormat(i18n.language, { day: "2-digit", month: "2-digit" }).format(d);
}

/** The latest journal entries beside the alarm, time and text; the full journal is one click away. */
export function RecentActivity({ alarmId, onOpen }: { alarmId: string; onOpen: () => void }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["journal", alarmId], queryFn: () => api.get<JournalEntry[]>(`/api/v1/alarms/${alarmId}/journal`) });
  const entries = q.data?.slice(0, SHOWN) ?? [];
  return (
    <section className="panel">
      <div className="panel-head">{t("alarm.tab_journal")}
        <span className="ph-right"><button type="button" className="link-btn" onClick={onOpen}>{t("common.open")}</button></span>
      </div>
      {q.data && !q.data.length && <div className="panel-body muted">{t("journal.empty")}</div>}
      {entries.length > 0 && (
        <ol className="kv-rows side journal-preview">
          {entries.map((e) => {
            const who = e.author_label.startsWith("connector:") ? e.author_label.slice(10) : e.author_label;
            return (
              <li key={e.id} className="kv-row" title={`${who} · ${formatDateTime(e.created_at)}`}>
                <time className="k mono" dateTime={e.created_at}>{when(e.created_at)}</time>
                <span className="v clamp-2">{e.body || t(`journal.type_${e.type}`)}</span>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
