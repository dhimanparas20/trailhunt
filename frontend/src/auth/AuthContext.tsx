/**
 * Auth state: bootstrap from a stored token, login/register/logout actions,
 * and the failure handler the API client calls when refresh dies.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { ApiError, setAuthFailureHandler, tokens } from "../api/client";
import * as api from "../api/auth";
import { openOffline, savedMe, wipeOffline } from "../lib/offline";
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

  /** Drop everything cached for the previous account. */
  const forget = useCallback(() => {
    wipeOffline();
    queryClient.clear();
    setOfflineSession(false);
  }, [queryClient]);

  const logout = useCallback(() => {
    api.logout();
    setUser(null);
    forget();
  }, [forget]);

  useEffect(() => {
    setAuthFailureHandler(() => {
      setUser(null);
      forget();
    });
    return () => setAuthFailureHandler(null);
  }, [forget]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!tokens.access && !tokens.refresh) {
        wipeOffline();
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
          api.logout();
          setUser(null);
          forget();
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
  }, [forget, signedIn]);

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

  const login = useCallback(async (email: string, password: string) => {
    const pair = await api.login(email, password);
    forget();
    tokens.set(pair.access, pair.refresh);
    signedIn(await api.fetchMe());
  }, [forget, signedIn]);

  const register = useCallback(async (payload: Parameters<typeof api.register>[0]) => {
    const result = await api.register(payload);
    forget();
    tokens.set(result.access, result.refresh);
    signedIn(await api.fetchMe());
  }, [forget, signedIn]);

  const loginWithGoogle = useCallback(async (credential: string) => {
    const result = await api.loginWithGoogle(credential);
    forget();
    tokens.set(result.access, result.refresh);
    signedIn(await api.fetchMe());
  }, [forget, signedIn]);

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
