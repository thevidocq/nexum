import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { AiRun, Analysis } from "../../api/types";

/** The analyses of an alarm, newest first: the first is the current assessment. */
export function useAnalyses(alarmId: string) {
  return useQuery({ queryKey: ["analysis", alarmId], queryFn: () => api.get<Analysis[]>(`/api/v1/alarms/${alarmId}/analysis`) });
}

/** AI analyses of an alarm, newest first; polled while one is queued or running. */
export function useAiRuns(alarmId: string, enabled = true) {
  const qc = useQueryClient();
  const runs = useQuery({
    queryKey: ["ai-runs", alarmId],
    enabled,
    queryFn: () => api.get<AiRun[]>(`/api/v1/alarms/${alarmId}/ai-runs`),
    refetchInterval: (query) => (query.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 3000 : false),
  });
  const start = useMutation({
    // No question: an analysis of the alarm; a question: one turn of its AI assistant.
    mutationFn: (question: string | undefined) => api.post<AiRun>(`/api/v1/alarms/${alarmId}/ai-runs`, question ? { question } : {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ai-runs", alarmId] }),
  });
  const latest = runs.data?.[0];
  const busy = !!latest && (latest.status === "queued" || latest.status === "running");
  return { runs, start, latest, busy, result: latest?.status === "succeeded" ? latest.result : null };
}

export const percent = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);
