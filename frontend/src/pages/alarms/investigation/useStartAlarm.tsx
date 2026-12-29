import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { ErrorAlert } from "../../../components/Feedback";
import { Modal } from "../../../components/Modal";
import { isAnalysed } from "../../cases/analysed";
import type { CaseDetail } from "../../cases/api";
import type { InvestigationApi } from "../useInvestigation";

/** Whether the case an alarm is in is to be proposed when the alarm's analysis is started: it is open and has others. */
export function proposesCase(inCase: Pick<CaseDetail, "state" | "alarms"> | undefined): boolean {
  return !!inCase && inCase.state !== "closed" && inCase.alarms.filter((a) => !a.duplicate_of).length > 1;
}

/** The case is being analysed: its alarms are part of that analysis, none is started on its own. */
export function caseGoing(inCase: Pick<CaseDetail, "state" | "investigation"> | undefined): boolean {
  return !!inCase && inCase.state !== "closed" && ["queued", "running"].includes(inCase.investigation?.status ?? "");
}

/** Starts the analysis from the page of an alarm. Of an alarm in a case it asks first: the alarm alone, or the whole
 *  case, whose page opens. `dialog`: to put in the page. */
export function useStartAlarm(inv: InvestigationApi, inCase?: CaseDetail): { start: () => void; dialog: ReactNode } {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [asking, setAsking] = useState(false);
  const whole = useMutation({
    mutationFn: (id: string) => api.post(`/api/v1/cases/${id}/investigations`, {}),
    onSuccess: (_, id) => {
      for (const key of ["investigations", "case", "cases", "case-counts", "alarms", "alarm-counts"]) void qc.invalidateQueries({ queryKey: [key] });
      navigate(`/cases/${id}`);
    },
    // Started by someone else meanwhile: the page then says so.
    onError: () => void qc.invalidateQueries({ queryKey: ["case"] }),
  });
  const start = () => {
    if (!proposesCase(inCase)) return inv.start.mutate(undefined);
    whole.reset();
    setAsking(true);
  };
  if (!asking || !inCase) return { start, dialog: null };
  const real = inCase.alarms.filter((a) => !a.duplicate_of);
  return { start, dialog: (
    <Modal title={t("investigation.in_case_title", { ref: inCase.ref })} onClose={() => setAsking(false)} footer={<>
      <button className="btn" type="button" disabled={whole.isPending}
        onClick={() => { setAsking(false); inv.start.mutate(undefined); }}>{t("investigation.in_case_alarm")}</button>
      <button className="btn primary" type="button" disabled={whole.isPending}
        onClick={() => whole.mutate(inCase.id)}>{t("investigation.in_case_whole")}</button>
    </>}>
      <p style={{ margin: 0 }}>{t("investigation.in_case_alarms", { total: real.length, done: real.filter(isAnalysed).length })}</p>
      <p className="muted" style={{ margin: 0 }}>{t(inCase.investigation?.status === "succeeded" ? "investigation.in_case_again" : "investigation.in_case_text")}</p>
      <ErrorAlert error={whole.error} />
    </Modal>
  ) };
}
