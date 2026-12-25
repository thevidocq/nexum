import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, api, isPassing } from "../../api/client";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { useListAddress } from "../../components/listAddress";
import { AlarmPage } from "../alarms/Detail";
import type { CaseDetail as Detail } from "./api";

/** One case: the page of its lead alarm (verdict, screening, timeline, actions) with the case's header, figures and
 *  overview (chain, entities). Keyed by the lead alarm, as the alarm page is. */
export function CaseDetail() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const listAddress = useListAddress();
  const q = useQuery({ queryKey: ["case", id], queryFn: () => api.get<Detail>(`/api/v1/cases/${id}`), refetchInterval: 30_000,
    retry: (n, e) => !(e instanceof ApiError && e.status === 404) && n < 3 });
  const last = useRef<Detail | null>(null);
  if (q.data) last.current = q.data;
  // Dissolved or merged while open (an approval took out its alarms, another analyst merged it): back to the former
  // lead alarm, or to the cases, with a note.
  useEffect(() => {
    if (!(q.error instanceof ApiError && q.error.status === 404 && q.error.code === "case_not_found")) return;
    toast.success(t("cases.gone"));
    const lead = last.current?.lead_alarm_id;
    navigate(lead ? `/alarms/${lead}` : listAddress("/cases"), { replace: true });
  }, [q.error]); // eslint-disable-line react-hooks/exhaustive-deps
  if (q.error && !(q.data && isPassing(q.error))) return <ErrorAlert error={q.error} />; // else the page stays (AlarmPage)
  if (!q.data) return <div className="muted">{t("common.loading")}</div>;
  const lead = q.data.lead_alarm_id ?? q.data.alarms.find((a) => !a.duplicate_of)?.id;
  if (!lead) return <div className="alert error">{t("cases.no_alarms")}</div>;
  return <AlarmPage key={lead} id={lead} kase={q.data} caseError={q.error} />;
}
