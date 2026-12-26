import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { ApiError, api } from "../../api/client";
import type { Investigation, InvestigationStep, SourceUpdate } from "../../api/types";

/** The alarm's investigations (newest first) with their steps; polled while one is going on. */
/** The alarm's investigations and their actions. `onStarted`: an investigation (or a follow-up) was just started
 *  here: the page shows its trace. */
export function useInvestigations(alarmId: string, enabled = true, onStarted?: () => void) {
  const qc = useQueryClient();
  const key = ["investigations", alarmId];
  const list = useQuery({
    queryKey: key,
    enabled,
    queryFn: () => api.get<Investigation[]>(`/api/v1/alarms/${alarmId}/investigations`),
    // Every 2.5 s while a run or a source update is going on; every 15 s otherwise, so that an investigation started
    // elsewhere (automatically, by a colleague) shows up without a reload.
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "queued" || r.status === "running"
      || r.source_update?.status === "pending" || r.source_update?.status === "sending") ? 2500 : 15_000),
  });
  /** After an action. The promise is the runs read again: an action stays pending until then, or a second click would
   *  send it once more on the version it has just changed. */
  const done = () => {
    const runs = qc.invalidateQueries({ queryKey: key });
    // The queue (AI verdict column, Awaiting/Running views) and the sidebar counts.
    void qc.invalidateQueries({ queryKey: ["alarms"] });
    void qc.invalidateQueries({ queryKey: ["alarm-counts"] });
    void qc.invalidateQueries({ queryKey: ["alarm-severity-counts"] });
    void qc.invalidateQueries({ queryKey: ["journal", alarmId] });
    // An approval or a run's end changes the case (alarms confirmed, taken out, linked) and the lists.
    void qc.invalidateQueries({ queryKey: ["case"] });
    void qc.invalidateQueries({ queryKey: ["cases"] });
    void qc.invalidateQueries({ queryKey: ["case-counts"] });
    void qc.invalidateQueries({ queryKey: ["alarm", alarmId] });
    return runs;
  };
  // A run that ends while the page is open: the case and the alarm are read again (its chain changed the case).
  const active = list.data?.some((r) => r.status === "queued" || r.status === "running") ?? false;
  const wasActive = useRef(active);
  useEffect(() => {
    if (wasActive.current && !active) void done();
    wasActive.current = active;
  }, [active]); // eslint-disable-line react-hooks/exhaustive-deps
  // Changed by someone else (409): the run is read again, so a retry uses its new version.
  const stale = (e: Error) => { if (e instanceof ApiError && e.status === 409) void done(); };
  const base = `/api/v1/alarms/${alarmId}/investigations`;
  const start = useMutation({
    // `wholeCase`: of a case, its other alarms are investigated again too.
    mutationFn: (request?: string | { wholeCase: true }) =>
      api.post<Investigation>(base, typeof request === "object" ? { whole_case: true } : request ? { request } : {}),
    onSuccess: () => { onStarted?.(); return done(); },
  });
  const approve = useMutation({
    mutationFn: (v: { run: Investigation; comment?: string; acknowledge?: boolean; caseAlarms?: string[];
      caseAlarmsOut?: string[] }) =>
      api.post(`${base}/${v.run.id}/approve`, { version: v.run.version, comment: v.comment,
        acknowledge_check: v.acknowledge ?? false, case_alarms: v.caseAlarms, case_alarms_out: v.caseAlarmsOut }),
    onSuccess: done,
    onError: stale,
  });
  const reject = useMutation({
    mutationFn: (v: { run: Investigation; reason: string; again: boolean }) =>
      api.post(`${base}/${v.run.id}/reject`, { version: v.run.version, reason: v.reason, investigate_again: v.again }),
    onSuccess: done,
    onError: stale,
  });
  const runHeld = useMutation({
    mutationFn: (v: { run: Investigation; step: InvestigationStep; query?: string }) =>
      api.post<InvestigationStep>(`${base}/${v.run.id}/steps/${v.step.seq}/run`, { version: v.step.version, query: v.query }),
    onSuccess: done,
  });
  const dismissHeld = useMutation({
    mutationFn: (v: { run: Investigation; step: InvestigationStep }) =>
      api.post(`${base}/${v.run.id}/steps/${v.step.seq}/dismiss`, { version: v.step.version }),
    onSuccess: done,
  });
  const resend = useMutation({
    mutationFn: (u: SourceUpdate) => api.post(`/api/v1/alarms/${alarmId}/source-updates/${u.id}/resend`, { version: u.version }),
    onSuccess: done,
    onError: stale,
  });
  const stop = useMutation({
    mutationFn: (run: Investigation) => api.post(`${base}/${run.id}/stop`, {}),
    onSuccess: done,
    onError: stale,
  });
  return { list, start, approve, reject, runHeld, dismissHeld, resend, stop };
}

export type InvestigationApi = ReturnType<typeof useInvestigations>;
