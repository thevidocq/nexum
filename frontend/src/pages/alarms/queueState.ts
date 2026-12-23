import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "../../api/client";
import type { AlarmQueueState, Me } from "../../api/types";
import { DEFAULT_SORT } from "../../components/SortHeader";

/* The alarm queue as the user left it: saved on their account on every change of view, sort or filter,
   and where sign-in takes them back. No saved state: the Open view. */

const AI_VIEWS = new Set(["awaiting", "needs_analyst", "failed", "running"]);
const SAVE_DELAY_MS = 800;

/** The queue's address for a saved state; a view the user may no longer use falls back to Open. */
export function alarmQueueUrl(state: AlarmQueueState | null, canUseAi: boolean): string {
  if (!state) return "/alarms";
  const p = new URLSearchParams();
  if (state.view !== "open" && (canUseAi || !AI_VIEWS.has(state.view))) p.set("view", state.view);
  if (state.sort !== DEFAULT_SORT) p.set("sort", state.sort);
  state.severity.forEach((s) => p.append("severity", s));
  if (state.organization_id) p.set("organization_id", state.organization_id);
  if (state.pool) p.set("pool", state.pool);
  if (state.connector_id) p.set("connector_id", state.connector_id);
  if (state.time) p.set("time", state.time);
  const qs = p.toString();
  return qs ? `/alarms?${qs}` : "/alarms";
}

const same = (a: AlarmQueueState | null | undefined, b: AlarmQueueState) =>
  !!a && a.view === b.view && a.sort === b.sort && a.organization_id === b.organization_id && (a.pool ?? null) === (b.pool ?? null)
  && a.connector_id === b.connector_id && (a.time ?? null) === (b.time ?? null) && [...a.severity].sort().join() === [...b.severity].sort().join();

/** Saves the queue's state on the account once it settles; off for a list opened from an alarm (related alarms). */
export function useSaveAlarmQueueState(state: AlarmQueueState, enabled: boolean): void {
  const qc = useQueryClient();
  const key = JSON.stringify(state);
  // The last state sent: an older request that answers late never overwrites a newer one.
  const sent = useRef<string | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const me = qc.getQueryData<Me | null>(["me"]);
    if (!me || same(me.alarm_queue_state, state)) return;
    const timer = window.setTimeout(() => {
      sent.current = key;
      api.put("/api/v1/account/alarm-queue", state)
        .then(() => {
          if (sent.current !== key) return;
          qc.setQueryData<Me | null>(["me"], (m) => (m ? { ...m, alarm_queue_state: state } : m));
        })
        .catch(() => undefined); // a preference: the queue works the same without it
    }, SAVE_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [key, enabled]); // eslint-disable-line react-hooks/exhaustive-deps
}
