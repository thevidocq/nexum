import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { SessionInfo } from "../../api/types";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";

/** The user's sessions: where and when, and ending any but this one. */
export function SessionsPanel() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api.get<SessionInfo[]>("/api/v1/account/sessions") });
  const revoke = useMutation({
    mutationFn: (id: string) => api.del(`/api/v1/account/sessions/${id}`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["sessions"] }),
    onError: (e) => toast.error(e),
  });
  return (
    <section className="panel">
      <div className="panel-head">{t("account.sessions")}{sessions.data && <span className="panel-count">{sessions.data.length}</span>}</div>
      <ErrorAlert error={sessions.error} />
      <div className="table-wrap">
        <table className="tbl">
          <thead><tr><th>{t("account.device")}</th><th>{t("audit.ip")}</th><th>{t("account.started")}</th>
            <th>{t("account.last_seen")}</th><th>{t("account.expires")}</th><th><span className="sr-only">{t("common.actions")}</span></th></tr></thead>
          <tbody>
            {sessions.data?.map((s) => (
              <tr key={s.id}>
                <td title={s.user_agent ?? ""}>{browserName(s.user_agent, t("account.browser_on"))}</td>
                <td className="mono muted">{s.ip ?? "—"}</td>
                <td className="mono muted">{formatDateTime(s.created_at)}</td>
                <td className="mono muted">{formatDateTime(s.last_seen_at)}</td>
                <td className="mono muted">{formatDateTime(s.expires_at)}</td>
                <td className="actions">{s.current ? <span className="muted">{t("account.this_session")}</span>
                  : <button className="btn small" type="button" disabled={revoke.isPending}
                      onClick={() => revoke.mutate(s.id)}>{t("account.end_session")}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** "Chrome on Windows" from a user agent; the full string stays as tooltip. */
export function browserName(ua: string | null, on: string): string {
  if (!ua) return "—";
  const browser = /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Firefox\//.test(ua) ? "Firefox"
    : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : null;
  const os = /Windows/.test(ua) ? "Windows" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS X/.test(ua) ? "macOS"
    : /Android/.test(ua) ? "Android" : /Linux/.test(ua) ? "Linux" : null;
  if (!browser) return ua.slice(0, 40);
  return os ? on.replace("{{browser}}", browser).replace("{{os}}", os) : browser;
}
