import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, api, isPassing } from "../../api/client";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { useListAddress } from "../../components/listAddress";
import { AlarmPage } from "../alarms/Detail";
import type { CaseDetail as Detail } from "./api";

/** One case: its verdict, state, owner and actions, on the page an alarm has, with the case's header, figures and overview
 *  (chain, entities). The alarm its verdict is about gives the page its source. */
export function CaseDetail() {
  const { id = "" } = useParams();
  return <OneCase key={id} id={id} />; // another case starts from a clean page
}

function OneCase({ id }: { id: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const listAddress = useListAddress();
  const q = useQuery({ queryKey: ["case", id], queryFn: () => api.get<Detail>(`/api/v1/cases/${id}`), refetchInterval: 30_000,
    retry: (n, e) => !(e instanceof ApiError && e.status === 404) && n < 3 });
  const last = useRef<Detail | null>(null);
  if (q.data) last.current = q.data;
  // Dissolved or merged while open (its alarms were taken out, another analyst merged it): back to the former
  // main alarm, or to the cases, with a note.
  useEffect(() => {
    if (!(q.error instanceof ApiError && q.error.status === 404 && q.error.code === "case_not_found")) return;
    toast.success(t("cases.gone"));
    const main = last.current?.main_alarm_id;
    navigate(main ? `/alarms/${main}` : listAddress("/cases"), { replace: true });
  }, [q.error]); // eslint-disable-line react-hooks/exhaustive-deps
  if (q.error && !(q.data && isPassing(q.error))) return <ErrorAlert error={q.error} />; // else the page stays (AlarmPage)
  if (!q.data) return <div className="muted">{t("common.loading")}</div>;
  const main = q.data.main_alarm_id ?? q.data.alarms.find((a) => !a.duplicate_of)?.id;
  if (!main) return <div className="alert error">{t("cases.no_alarms")}</div>;
  return <AlarmPage key={q.data.id} id={main} kase={q.data} caseError={q.error} />;
}
