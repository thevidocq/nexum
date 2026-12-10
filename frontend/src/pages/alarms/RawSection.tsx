import { useQuery } from "@tanstack/react-query";
import { forwardRef } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { ErrorAlert } from "../../components/Feedback";

/** The original event as the source sent it, last in the overview: closed by default, read only when opened. */
export const RawSection = forwardRef<HTMLDivElement, { alarmId: string; open: boolean; onToggle: () => void }>(
  function RawSection({ alarmId, open, onToggle }, ref) {
    const { t } = useTranslation();
    const q = useQuery({ queryKey: ["alarm-raw", alarmId], enabled: open,
      queryFn: () => api.get<unknown>(`/api/v1/alarms/${alarmId}/raw`) });
    return (
      <div className="pgroup" ref={ref}>
        <h3 className="pgroup-h">{t("alarm.tab_raw")}
          <button type="button" className="link-btn" onClick={onToggle}>{t(open ? "alarm.raw_hide" : "alarm.raw_show")}</button>
        </h3>
        {open && (
          <>
            <ErrorAlert error={q.error} />
            {q.data !== undefined && <pre className="raw">{JSON.stringify(q.data, null, 2)}</pre>}
            {q.isLoading && <div className="muted">{t("common.loading")}</div>}
          </>
        )}
      </div>
    );
  });
