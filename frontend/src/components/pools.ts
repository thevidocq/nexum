import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "../api/client";

/** A personal, named set of organizations. `version` guards an edit against a change made elsewhere. */
export interface OrgPool { id: string; name: string; organization_ids: string[]; version: number }

export const POOLS_KEY = ["org-pools"];

/** `?organization_id=…` for the counters of a queue filtered by these organizations; empty for all. */
export const organizationQuery = (ids: string[]) => (ids.length ? `?${new URLSearchParams(ids.map((id) => ["organization_id", id]))}` : "");

/** The user's pools and the one a queue is filtered by. A queue must not load before `ready`: with the pool still
 *  unknown it would ask for every organization and show it under the pool's name. A pool that no longer exists (deleted,
 *  or a link from another user) is reported through `onMissing`, so that the filter is dropped, never silently ignored. */
export function useOrgPools(poolId: string, onMissing: () => void) {
  const { data, error } = useQuery({ queryKey: POOLS_KEY, queryFn: () => api.get<OrgPool[]>("/api/v1/account/pools") });
  const active = data?.find((p) => p.id === poolId);
  const missing = !!poolId && !!data && !active;
  useEffect(() => { if (missing) onMissing(); }, [missing]); // eslint-disable-line react-hooks/exhaustive-deps
  return { pools: data ?? [], organizationIds: active?.organization_ids ?? [], ready: !poolId || !!active, error: poolId ? error : null };
}
