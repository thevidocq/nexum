import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { copyText } from "../../components/clipboard";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";

/** The original event as the source sent it, on the right of the page in the assistant's place (over it on phones):
 *  read only when opened, with *Copy* and the link to the source. Closes with × or Escape. */
export function RawPanel({ alarmId, reference, sourceUrl, source, onClose }: {
  alarmId: string; reference: string; sourceUrl: string | null; source: string; onClose: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const q = useQuery({ queryKey: ["alarm-raw", alarmId], queryFn: () => api.get<unknown>(`/api/v1/alarms/${alarmId}/raw`) });
  const text = q.data === undefined ? "" : JSON.stringify(q.data, null, 2);
  useEffect(() => {
    document.documentElement.classList.add("assistant-open");
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => { document.documentElement.classList.remove("assistant-open"); window.removeEventListener("keydown", esc); };
  }, [onClose]);

  return (
    <aside className="assistant raw-panel" aria-label={t("alarm.tab_raw")}>
      <header className="assistant-head">
        <div className="assistant-title">
          <h2>{t("alarm.tab_raw")}</h2>
          {reference && <span className="muted mono">{reference}</span>}
        </div>
        <button type="button" className="icon-btn" onClick={onClose} aria-label={t("common.close")} title={t("common.close")}>
          <Icon name="x" />
        </button>
      </header>
      <div className="raw-actions">
        <button type="button" className="btn small" disabled={!text}
          onClick={async () => { if (await copyText(text)) toast.success(t("common.copied")); }}>{t("common.copy")}</button>
        {sourceUrl && <a className="btn small" href={sourceUrl} target="_blank" rel="noopener noreferrer">
          {t("alarm.open_in_source_named", { source })}</a>}
      </div>
      <div className="assistant-body">
        <ErrorAlert error={q.error} />
        {q.isLoading && <div className="muted">{t("common.loading")}</div>}
        {text && <pre className="raw">{text}</pre>}
      </div>
    </aside>
  );
}
