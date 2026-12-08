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
  // The analyst's judgement of a reply: shown at once, put back if the server refuses it.
  const feedback = useMutation({
    mutationFn: ({ id, value }: { id: string; value: 1 | -1 | null }) =>
      api.put(`/api/v1/alarms/${alarmId}/ai-runs/${id}/feedback`, { value }),
    onMutate: ({ id, value }) => {
      const before = qc.getQueryData<AiRun[]>(["ai-runs", alarmId]);
      qc.setQueryData<AiRun[]>(["ai-runs", alarmId], (all) => all?.map((r) => (r.id === id ? { ...r, feedback: value } : r)));
      return { before };
    },
    onError: (_e, _v, ctx) => { if (ctx?.before) qc.setQueryData(["ai-runs", alarmId], ctx.before); },
  });
  const latest = runs.data?.[0];
  const busy = !!latest && (latest.status === "queued" || latest.status === "running");
  return { runs, start, feedback, latest, busy, result: latest?.status === "succeeded" ? latest.result : null };
}

export const percent = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);
