import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, type ReactNode } from "react";
import { api, ApiError } from "../api/client";
import type { Me } from "../api/types";
import { setLanguage } from "../i18n";
import { applyTheme } from "../theme";

interface AuthState {
  me: Me | null;
  loading: boolean;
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
  });
  const me = q.data ?? null;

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

  return <Ctx.Provider value={{ me, loading: q.isLoading, can, refresh, signOut }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
