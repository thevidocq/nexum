import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { ApiError, api } from "../../../api/client";
import { newKey } from "../../../components/AlarmBits";

export interface PlaybookSource {
  integration_id: string;
  integration: string;
  product: string;
  playbooks: { id: string; name: string; description?: string | null; url?: string | null }[];
  error: string | null;
}

export interface PlaybookRun {
  id: string;
  status: "pending" | "sending" | "sent" | "dead";
  playbook: string;
  product: string;
  integration: string;
  requested_by: string;
  created_at: string;
  sent_at: string | null;
  last_error_code: string | null;
  last_error: string | null;
  run_id: string | null;
  run_url: string | null;
  run_state: string | null;
  version: number;
}

/** The organization's SOAR playbooks (read when the panel opens) and the starts on this alarm. */
export function usePlaybooks(alarmId: string, canRun: boolean) {
  const qc = useQueryClient();
  const runsKey = ["playbook-runs", alarmId];
  const sources = useQuery({
    queryKey: ["playbooks", alarmId], enabled: canRun, staleTime: 60_000,
    queryFn: () => api.get<PlaybookSource[]>(`/api/v1/alarms/${alarmId}/playbooks`),
  });
  const runs = useQuery({
    queryKey: runsKey,
    queryFn: () => api.get<PlaybookRun[]>(`/api/v1/alarms/${alarmId}/playbook-runs`),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "pending" || r.status === "sending") ? 2500 : false),
  });
  const done = () => {
    void qc.invalidateQueries({ queryKey: runsKey });
    void qc.invalidateQueries({ queryKey: ["journal", alarmId] });
  };
  const key = useRef(newKey()); // of the start being confirmed: the same when it is sent again after a lost answer
  const start = useMutation({
    mutationFn: (b: { integration_id: string; playbook_id: string; playbook_name: string }) =>
      api.create<PlaybookRun>(`/api/v1/alarms/${alarmId}/playbook-runs`, b, key.current),
    onSettled: done, // also after an error: the answer may be lost and the start under way
  });
  const resend = useMutation({
    mutationFn: (r: PlaybookRun) => api.post<void>(`/api/v1/alarms/${alarmId}/playbook-runs/${r.id}/resend`, { version: r.version }),
    onSuccess: done,
    onError: (e) => { if (e instanceof ApiError && e.status === 409) done(); },  // changed meanwhile: read again
  });
  const confirm = () => { key.current = newKey(); start.reset(); };
  return { sources, runs, start, confirm, resend };
}
