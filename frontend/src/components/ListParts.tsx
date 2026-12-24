import type { MouseEvent } from "react";
import { useTranslation } from "react-i18next";
import { formatDateTime } from "../i18n";

/* The parts the alarm queue and the case list share, so the two pages look and behave alike. */

/** When the list was last read, at the right of the page's title. */
export function ListUpdated({ at }: { at: number }) {
  const { t } = useTranslation();
  return <span className="muted" style={{ fontSize: 12 }}>
    {t("alarms.updated", { time: at ? formatDateTime(new Date(at).toISOString()) : "—" })}</span>;
}

/** With a filter on: how many rows it leaves, and the way to clear it. */
export function FiltersApplied({ text, onClear }: { text: string; onClear: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="filters-applied">
      <span>{text}</span>
      <button type="button" onClick={onClear}>{t("alarms.clear_filters")}</button>
    </div>
  );
}

/** Under the table: how many rows are shown, and more of them. */
export function ListFooter({ shown, total, onMore, loading }: { shown: number; total: number; onMore?: () => void; loading?: boolean }) {
  const { t } = useTranslation();
  return (
    <div className="toolbar" style={{ borderBottom: 0, borderTop: "1px solid var(--border)" }}>
      <span className="muted" style={{ fontSize: 12 }}>{t("alarms.shown", { shown, total })}</span>
      {onMore && <button className="btn small" type="button" style={{ marginLeft: "auto" }} onClick={onMore} disabled={loading}>
        {t("common.load_more")}</button>}
    </div>
  );
}

/** A click on a row's title: the row opens the page. With Ctrl, Cmd or Shift the link does it, in a new tab or window. */
export function titleClick(e: MouseEvent) {
  if (e.ctrlKey || e.metaKey || e.shiftKey) e.stopPropagation();
  else e.preventDefault();
}
