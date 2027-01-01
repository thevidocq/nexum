import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useRef, type ReactNode } from "react";
import { api, ApiError } from "../api/client";
import type { Me } from "../api/types";
import { setLanguage, setTimeFormat } from "../i18n";
import { applyTheme } from "../theme";

interface AuthState {
  me: Me | null;
  loading: boolean;
  /** The server did not say who is signed in: it is not the same as signed out. */
  error: unknown;
  can: (permission: string) => boolean;
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const q = useQuery<Me | null>({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api.get<Me>("/api/v1/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
    refetchInterval: (x) => (x.state.status === "error" && !x.state.data ? 5_000 : false), // until it answers
  });
  const me = q.data ?? null;
  // Before the pages are drawn, not in an effect after: the times on them are written while they are.
  setTimeFormat(me?.time_zone, me?.hour_format);

  // Another account in the same browser (signed in from another tab): nothing of the one before stays on screen.
  const was = useRef(me?.id);
  useEffect(() => {
    if (was.current && me && was.current !== me.id) void qc.resetQueries({ predicate: (x) => x.queryKey[0] !== "me" });
    was.current = me?.id;
  }, [me?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (me?.language) setLanguage(me.language);
  }, [me?.language]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (me?.theme) applyTheme(me.theme);
  }, [me?.theme]);

  useEffect(() => {
    const onLost = () => {
      qc.setQueryData(["me"], null);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    };
    window.addEventListener("nexum:unauthenticated", onLost);
    return () => window.removeEventListener("nexum:unauthenticated", onLost);
  }, [qc]);

  const refresh = useCallback(async () => {
    await qc.invalidateQueries({ queryKey: ["me"] });
  }, [qc]);

  const signOut = useCallback(async () => {
    try {
      await api.post("/api/v1/auth/logout");
    } finally {
      // First "no user": the sign-in page replaces the app and every other query unmounts with it.
      // Then drop the rest of the cache. Clearing first would detach the "me" observer from the cache,
      // leaving the app on screen with a signed-out session (and polling queries answering 401).
      await qc.cancelQueries();
      qc.setQueryData(["me"], null);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    }
  }, [qc]);

  const can = useCallback((p: string) => !!me?.permissions.includes(p), [me]);

  return <Ctx.Provider value={{ me, loading: q.isLoading, error: q.data === undefined ? q.error ?? q.failureReason : null, can, refresh, signOut }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
