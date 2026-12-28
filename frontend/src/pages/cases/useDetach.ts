import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { useToast } from "../../components/Feedback";
import { useListAddress } from "../../components/listAddress";
import type { CaseDetail } from "./api";
import { staleCase } from "./staleCase";

/** Takes an alarm out of the case, at once. One change of the case at a time: the next one needs the version this one gives it. */
export function useDetach(kase: CaseDetail) {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const listAddress = useListAddress();
  const changing = ["case-change", kase.id];
  const busy = useIsMutating({ mutationKey: changing }) > 0;
  const detach = useMutation({
    mutationKey: changing,
    mutationFn: (alarmId: string) => api.post<CaseDetail & { dissolved?: boolean }>(`/api/v1/cases/${kase.id}/alarms/${alarmId}/detach`, { version: kase.version }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["cases"] });
      void qc.invalidateQueries({ queryKey: ["case-counts"] });
      // The verdict of the case is superseded when it was about this alarm.
      void qc.invalidateQueries({ queryKey: ["investigations", kase.id] });
      if (r.dissolved) navigate(listAddress("/cases")); else qc.setQueryData(["case", kase.id], r);
    },
    onError: (e) => { toast.error(e); staleCase(qc, e, kase.id); },
  });
  return { busy, detach };
}
