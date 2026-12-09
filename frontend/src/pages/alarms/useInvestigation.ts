import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Investigation, InvestigationStep } from "../../api/types";

/** The alarm's investigations (newest first) with their steps; polled while one is going on. */
export function useInvestigations(alarmId: string, enabled = true) {
  const qc = useQueryClient();
  const key = ["investigations", alarmId];
  const list = useQuery({
    queryKey: key,
    enabled,
    queryFn: () => api.get<Investigation[]>(`/api/v1/alarms/${alarmId}/investigations`),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 2500 : false),
  });
  const done = () => {
    void qc.invalidateQueries({ queryKey: key });
    void qc.invalidateQueries({ queryKey: ["review"] });
    void qc.invalidateQueries({ queryKey: ["review-counts"] });
    void qc.invalidateQueries({ queryKey: ["journal", alarmId] });
  };
  const base = `/api/v1/alarms/${alarmId}/investigations`;
  const start = useMutation({
    mutationFn: (request?: string) => api.post<Investigation>(base, request ? { request } : {}),
    onSuccess: done,
  });
  const approve = useMutation({
    mutationFn: (v: { run: Investigation; comment?: string; tags?: string[] }) =>
      api.post(`${base}/${v.run.id}/approve`, { version: v.run.version, comment: v.comment, tags: v.tags }),
    onSuccess: done,
  });
  const reject = useMutation({
    mutationFn: (v: { run: Investigation; reason: string }) =>
      api.post(`${base}/${v.run.id}/reject`, { version: v.run.version, reason: v.reason }),
    onSuccess: done,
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
  return { list, start, approve, reject, runHeld, dismissHeld };
}

export type InvestigationApi = ReturnType<typeof useInvestigations>;
