/**
 * Auth state: bootstrap from a stored token, login/register/logout actions,
 * and the failure handler the API client calls when refresh dies.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { ApiError, setAuthFailureHandler, tokens } from "../api/client";
import * as api from "../api/auth";
import { applyEffectiveTheme, hasStoredTheme } from "../lib/theme";

interface AuthState {
  user: api.Me | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: Parameters<typeof api.register>[0]) => Promise<void>;
  loginWithGoogle: (credential: string) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<api.Me | null>(null);
  const [ready, setReady] = useState(false);
  const queryClient = useQueryClient();

  const logout = useCallback(() => {
    api.logout();
    setUser(null);
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    setAuthFailureHandler(() => {
      setUser(null);
    });
    return () => setAuthFailureHandler(null);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!tokens.access && !tokens.refresh) {
        setReady(true);
        return;
      }
      try {
        const me = await api.fetchMe();
        if (!cancelled) setUser(me);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          api.logout();
        }
      } finally {
        if (!cancelled) setReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Theme defaults follow the sign-in state: light for visitors, OS
  // preference once signed in — an explicit toggle (stored) always wins.
  useEffect(() => {
    if (!ready) return;
    if (hasStoredTheme()) return;
    applyEffectiveTheme(Boolean(user));
  }, [ready, user]);

  const login = useCallback(async (email: string, password: string) => {
    const pair = await api.login(email, password);
    tokens.set(pair.access, pair.refresh);
    const me = await api.fetchMe();
    setUser(me);
  }, []);

  const register = useCallback(async (payload: Parameters<typeof api.register>[0]) => {
    const result = await api.register(payload);
    tokens.set(result.access, result.refresh);
    const me = await api.fetchMe();
    setUser(me);
  }, []);

  const loginWithGoogle = useCallback(async (credential: string) => {
    const result = await api.loginWithGoogle(credential);
    tokens.set(result.access, result.refresh);
    const me = await api.fetchMe();
    setUser(me);
  }, []);

  const refreshUser = useCallback(async () => {
    const me = await api.fetchMe();
    setUser(me);
  }, []);

  const value = useMemo(
    () => ({ user, ready, login, register, loginWithGoogle, logout, refreshUser }),
    [user, ready, login, register, loginWithGoogle, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside <AuthProvider>");
  return context;
}
