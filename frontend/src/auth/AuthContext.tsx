/**
 * Auth state: bootstrap from a stored token, login/register/logout actions,
 * and the failure handler the API client calls when refresh dies.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { ApiError, SESSION_KEY, setAuthFailureHandler, tokens, tokenUser } from "../api/client";
import * as api from "../api/auth";
import { resumePush } from "../lib/notifications";
import { expireOffline, openOffline, savedMe, wipeOffline } from "../lib/offline";
import { applyEffectiveTheme, hasStoredTheme } from "../lib/theme";

interface AuthState {
  user: api.Me | null;
  ready: boolean;
  /** Started without signal from the saved copy; only saved trips work. */
  offlineSession: boolean;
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
  const [offlineSession, setOfflineSession] = useState(false);
  const queryClient = useQueryClient();

  /** A confirmed account: the offline copy now belongs to it. */
  const signedIn = useCallback((me: api.Me) => {
    openOffline(me);
    setUser(me);
    setOfflineSession(false);
  }, []);

  /** The session is over without the person asking for it. */
  const expire = useCallback(() => {
    expireOffline();
    queryClient.clear();
    setOfflineSession(false);
    setUser(null);
  }, [queryClient]);

  const logout = useCallback(() => {
    api.logout();
    expire();
    wipeOffline();
  }, [expire]);

  useEffect(() => {
    setAuthFailureHandler(expire);
    return () => setAuthFailureHandler(null);
  }, [expire]);

  // Another tab signed out, or signed in as someone else.
  const userId = user?.id;
  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key !== SESSION_KEY && event.key !== null) return;
      if (!tokens.refresh) return expire();
      if (userId === undefined) return void api.fetchMe().then(signedIn, () => {});
      const next = tokenUser(tokens.refresh);
      if (next !== null && next !== String(userId)) window.location.reload();
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [expire, signedIn, userId]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!tokens.access && !tokens.refresh) {
        expireOffline();
        setReady(true);
        return;
      }
      const saved = savedMe();
      // With a saved copy, do not keep a weak signal waiting.
      const timer = saved
        ? window.setTimeout(() => {
            if (cancelled) return;
            openOffline(saved);
            setUser(saved);
            setOfflineSession(true);
            setReady(true);
          }, 6000)
        : undefined;
      try {
        const me = await api.fetchMe();
        if (!cancelled) signedIn(me);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          tokens.clear();
          expire();
        } else if (!cancelled && saved && !(error instanceof ApiError && error.status < 500 && error.status !== 429)) {
          openOffline(saved);
          setUser(saved);
          setOfflineSession(true);
        }
      } finally {
        window.clearTimeout(timer);
        if (!cancelled) setReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [expire, signedIn]);

  // Back in range: swap the saved identity for the real account.
  useEffect(() => {
    if (!offlineSession) return;
    const retry = () => void api.fetchMe().then(signedIn, () => {});
    const timer = window.setInterval(retry, 15_000);
    window.addEventListener("online", retry);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("online", retry);
    };
  }, [offlineSession, signedIn]);

  // Theme defaults follow the sign-in state: light for visitors, OS
  // preference once signed in — an explicit toggle (stored) always wins.
  useEffect(() => {
    if (!ready) return;
    if (hasStoredTheme()) return;
    applyEffectiveTheme(Boolean(user));
  }, [ready, user]);

  /** Nothing of the previous account stays, except unsent ticks if it is the same one. */
  const start = useCallback(async (pair: { access: string; refresh: string }) => {
    expireOffline();
    queryClient.clear();
    setOfflineSession(false);
    tokens.set(pair.access, pair.refresh);
    signedIn(await api.fetchMe());
    void resumePush();
  }, [queryClient, signedIn]);

  const login = useCallback(
    async (email: string, password: string) => start(await api.login(email, password)),
    [start],
  );

  const register = useCallback(
    async (payload: Parameters<typeof api.register>[0]) => start(await api.register(payload)),
    [start],
  );

  const loginWithGoogle = useCallback(
    async (credential: string) => start(await api.loginWithGoogle(credential)),
    [start],
  );

  const refreshUser = useCallback(async () => {
    signedIn(await api.fetchMe());
  }, [signedIn]);

  const value = useMemo(
    () => ({ user, ready, offlineSession, login, register, loginWithGoogle, logout, refreshUser }),
    [user, ready, offlineSession, login, register, loginWithGoogle, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside <AuthProvider>");
  return context;
}
