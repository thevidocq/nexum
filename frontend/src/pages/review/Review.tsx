import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { ReviewItem, ReviewView } from "../../api/types";
import { SeverityLabel } from "../../components/AlarmBits";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { answered } from "../alarms/VerdictCard";

const VIEWS: ReviewView[] = ["awaiting", "needs_analyst", "running", "approved_today", "all"];
const REFRESH_MS = 15_000;

/** What needs a person: the agent's verdicts to approve, the alarms it could not conclude, the investigations
 *  under way. One row per alarm (its latest investigation). */
export function Review() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const view = (VIEWS.includes(params.get("view") as ReviewView) ? params.get("view") : "awaiting") as ReviewView;
  const counts = useQuery({ queryKey: ["review-counts"], refetchInterval: REFRESH_MS,
    queryFn: () => api.get<Record<ReviewView, number>>("/api/v1/review/counts") });
  const list = useQuery({ queryKey: ["review", view], refetchInterval: REFRESH_MS,
    queryFn: () => api.get<ReviewItem[]>(`/api/v1/review?view=${view}`) });
  const rows = list.data ?? [];
  const open = (id: string) => navigate(`/alarms/${id}?tab=investigation&from=review`);

  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("review.title")} />
      <div className="view-chips" role="tablist">
        {VIEWS.map((v) => (
          <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setParams({ view: v })}>
            {t(`review.view_${v}`)}{v !== "all" && <span className="mono">{counts.data?.[v] ?? "–"}</span>}
          </button>
        ))}
      </div>
      <section className="panel">
        <ErrorAlert error={list.error} />
        <div className="table-wrap">
          <table className="tbl queue review">
            <colgroup><col className="c-sev" /><col /><col className="c-update" /><col className="c-verdict" /><col className="c-review" /><col className="c-age" /></colgroup>
            <thead>
              <tr>
                <th>{t("alarm.severity")}</th>
                <th>{t("alarms.col_alarm")}</th>
                <th>{t("review.col_classification")}</th>
                <th>{t("review.col_verdict")}</th>
                <th>{t("review.col_review")}</th>
                <th style={{ textAlign: "right" }}>{t("alarm.age")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const inv = r.investigation;
                const v = inv.result?.verdict;
                const running = inv.status === "queued" || inv.status === "running";
                return (
                  <tr key={r.alarm_id} className={`clickable sev-row ${r.severity}`} onClick={() => open(r.alarm_id)}>
                    <td><SeverityLabel severity={r.severity} /></td>
                    <td className="alarm-cell">
                      <a className="alarm-title" href={`/alarms/${r.alarm_id}`} onClick={(e) => e.preventDefault()}>{r.title}</a>
                      <div className="alarm-sub">{r.organization}{r.external_ref && <><span className="sep">·</span><span className="mono">{r.external_ref}</span></>}</div>
                    </td>
                    <td>{v?.category && r.triage && v.category !== r.triage.category
                      ? <>{t(`category.${v.category}`)}<div className="alarm-sub"><s>{t(`category.${r.triage.category}`)}</s> · {t("review.reclassified")}</div></>
                      : r.triage ? <>{t(`category.${r.triage.category}`)}
                        {r.triage.severity && <div className="alarm-sub">{t("investigation.triage_severity", { severity: t(`severity.${r.triage.severity}`) })}</div>}</>
                      : <span className="muted">—</span>}</td>
                    <td>
                      {running ? <span className="muted with-spinner"><span className="spinner" aria-hidden="true" />{t("review.in_progress")}</span>
                        : v ? <>{v.outcome ? t(`outcome.${v.outcome}`) : t("investigation.undetermined")}
                          <div className="alarm-sub">{Math.round(v.confidence * 100)}%<span className="sep">·</span>
                            {(v.questions?.length ?? 0) > 0 ? t("review.verified", { done: answered(v), total: v.questions!.length }) : t("review.evidence", { count: v.evidence.length })}</div></>
                        : <span className="tag danger">{t("review.no_verdict")}</span>}
                    </td>
                    <td><span className={`tag ${inv.review_state === "needs_analyst" ? "warn" : ""}`}>
                      {t(`review.state_${running ? "running" : inv.review_state}`)}</span></td>
                    <td className="mono muted" style={{ textAlign: "right" }} title={formatDateTime(r.alarm_created_at)}>{formatRelative(r.alarm_created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!list.isLoading && rows.length === 0 && <div className="empty">{t(`review.empty_${view}`)}</div>}
        </div>
      </section>
    </>
  );
}
