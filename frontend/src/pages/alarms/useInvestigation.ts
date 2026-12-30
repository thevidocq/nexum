import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { ApiError, api } from "../../api/client";
import type { Investigation, InvestigationStep, SourceUpdate } from "../../api/types";

const isRunning = (r: Investigation) => r.status === "queued" || r.status === "running";
/** An update of the source that the run made is on its way. */
const isSending = (r: Investigation) => r.source_updates.some((u) => u.status === "pending" || u.status === "sending");

/** What an analyst asks the agent in the follow-up form: its error is shown there, that of any other start in the band. */
export interface Asked { ask: string }
export const isAsked = (v: unknown): v is Asked => typeof v === "object" && v !== null && "ask" in v;

/** The investigations of the alarm, or with `caseId` those of the case (newest first), with their steps and their
 *  actions; polled while one is going on. `onStarted`: an investigation (or a follow-up) was just started
 *  here: the page shows its trace. */
export function useInvestigations(alarmId: string, enabled = true, onStarted?: () => void, caseId?: string) {
  const qc = useQueryClient();
  const key = ["investigations", caseId ?? alarmId];
  const at = caseId ? `/api/v1/cases/${caseId}/investigations` : `/api/v1/alarms/${alarmId}/investigations`;
  const list = useQuery({
    queryKey: key,
    enabled,
    queryFn: () => api.get<Investigation[]>(at),
    // Every 2.5 s while a run or a source update is going on; every 15 s otherwise, so that an investigation started
    // elsewhere (automatically, by a colleague) shows up without a reload.
    refetchInterval: (q) => (q.state.data?.some((r) => isRunning(r) || isSending(r)) ? 2500 : 15_000),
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
  // A run, or an update of the source, that ends while the page is open: the case, the alarm and the timeline are read again.
  const running = list.data?.some(isRunning) ?? false;
  const sending = list.data?.some(isSending) ?? false;
  const was = useRef({ running, sending });
  useEffect(() => {
    if ((was.current.running && !running) || (was.current.sending && !sending)) void done();
    was.current = { running, sending };
  }, [running, sending]); // eslint-disable-line react-hooks/exhaustive-deps
  // Changed by someone else (409): the run is read again, so a retry uses its new version.
  const stale = (e: Error) => { if (e instanceof ApiError && e.status === 409) void done(); };
  /** A run is at the address of the alarm it is about. */
  const of = (run: Investigation) => `/api/v1/alarms/${run.alarm_id}/investigations/${run.id}`;
  const start = useMutation({
    // `wholeCase`: of a case, its other alarms are investigated again too.
    mutationFn: (v?: string | Asked | { wholeCase: true }) => {
      const request = isAsked(v) ? v.ask : v;
      return api.post<Investigation>(at, typeof request === "object" ? { whole_case: true } : request ? { request } : {});
    },
    onSuccess: () => { onStarted?.(); return done(); },
    onError: stale,
  });
  // What a refused start said holds until the investigations change (a colleague started one: the band shows it).
  const newest = list.data?.[0];
  useEffect(() => { if (start.isError) start.reset(); }, [newest?.id, newest?.status]); // eslint-disable-line react-hooks/exhaustive-deps
  const approve = useMutation({
    mutationFn: (v: { run: Investigation; comment?: string; acknowledge?: boolean; caseAlarms?: string[];
      caseAlarmsOut?: string[] }) =>
      api.post(`${of(v.run)}/approve`, { version: v.run.version, comment: v.comment,
        acknowledge_check: v.acknowledge ?? false, case_alarms: v.caseAlarms, case_alarms_out: v.caseAlarmsOut }),
    onSuccess: done,
    onError: stale,
  });
  const reject = useMutation({
    mutationFn: (v: { run: Investigation; reason: string; again: boolean }) =>
      api.post(`${of(v.run)}/reject`, { version: v.run.version, reason: v.reason, investigate_again: v.again }),
    onSuccess: done,
    onError: stale,
  });
  const runHeld = useMutation({
    mutationFn: (v: { run: Investigation; step: InvestigationStep; query?: string }) =>
      api.post<InvestigationStep>(`${of(v.run)}/steps/${v.step.seq}/run`, { version: v.step.version, query: v.query }),
    onSuccess: done,
    onError: stale,
  });
  const dismissHeld = useMutation({
    mutationFn: (v: { run: Investigation; step: InvestigationStep }) =>
      api.post(`${of(v.run)}/steps/${v.step.seq}/dismiss`, { version: v.step.version }),
    onSuccess: done,
    onError: stale,
  });
  const resend = useMutation({
    // Each at the address of its own alarm; one that is refused does not stop the others.
    mutationFn: async (list: SourceUpdate[]) => {
      const sent = await Promise.allSettled(list.map((u) =>
        api.post(`/api/v1/alarms/${u.alarm_id}/source-updates/${u.id}/resend`, { version: u.version })));
      const refused = sent.find((x) => x.status === "rejected");
      if (refused) throw refused.reason;
    },
    onSettled: done,
  });
  const stop = useMutation({
    mutationFn: (run: Investigation) => api.post(`${of(run)}/stop`, {}),
    onSuccess: done,
    onError: stale,
  });
  return { list, start, approve, reject, runHeld, dismissHeld, resend, stop };
}

export type InvestigationApi = ReturnType<typeof useInvestigations>;
