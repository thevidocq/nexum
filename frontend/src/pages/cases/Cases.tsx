import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import { SeverityLabel } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import type { CaseItem } from "./api";

/** Cases: alarms of one organization correlated at import (duplicates of one detection, or one attack chain on an
 *  account or a host), with at least one open alarm; or all of them. */
export function Cases() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const all = params.get("view") === "all";
  const list = useQuery({ queryKey: ["cases", all], refetchInterval: 30_000,
    queryFn: () => api.get<CaseItem[]>(`/api/v1/cases${all ? "?all=true" : ""}`) });
  const rows = list.data ?? [];
  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("cases.title")} />
      <div className="view-chips" role="tablist">
        {(["open", "all"] as const).map((v) => (
          <button key={v} type="button" role="tab" aria-selected={(v === "all") === all} onClick={() => setParams(v === "all" ? { view: "all" } : {})}>
            {t(`cases.view_${v}`)}
          </button>
        ))}
      </div>
      <section className="panel">
        <ErrorAlert error={list.error} />
        <div className="table-wrap">
          <table className="tbl queue">
            <colgroup><col className="c-sev" /><col className="c-id" /><col /><col style={{ width: 90 }} /><col style={{ width: 150 }} /><col className="c-age" /></colgroup>
            <thead><tr>
              <th>{t("alarm.severity")}</th><th>{t("cases.col_case")}</th><th>{t("cases.col_title")}</th>
              <th style={{ textAlign: "right" }}>{t("cases.col_alarms")}</th><th>{t("cases.col_reason")}</th>
              <th style={{ textAlign: "right" }}>{t("cases.col_updated")}</th>
            </tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className={`clickable sev-row ${c.severity}`} onClick={() => navigate(`/cases/${c.id}`)}>
                  <td><SeverityLabel severity={c.severity} /></td>
                  <td className="mono">{c.ref}</td>
                  <td className="alarm-cell">
                    <a className="alarm-title" href={`/cases/${c.id}`} onClick={(e) => e.preventDefault()}>{c.title}</a>
                    <div className="alarm-sub">{c.organization}{c.shared && <><span className="sep">·</span><span className="mono">{c.shared}</span></>}</div>
                  </td>
                  <td className="mono" style={{ textAlign: "right" }}>{c.alarm_count}</td>
                  <td>{t(`cases.reason_${c.reason}`)}</td>
                  <td className="mono muted" style={{ textAlign: "right" }} title={formatDateTime(c.updated_at)}>{formatRelative(c.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!list.isLoading && rows.length === 0 && <div className="empty">{t(all ? "cases.empty_all" : "cases.empty")}</div>}
        </div>
      </section>
    </>
  );
}
