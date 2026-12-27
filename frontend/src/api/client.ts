/**
 * API client: JWT in Authorization headers, single-flight refresh on 401,
 * consistent error shape ({message, errors}) from the backend envelope.
 */

import { setReachable } from "../lib/network";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

const ACCESS_KEY = "trailhunt_access";
const REFRESH_KEY = "trailhunt_refresh";

export class ApiError extends Error {
  status: number;
  errors: Record<string, unknown>;

  constructor(status: number, message: string, errors: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.errors = errors;
  }
}

/** The API's message for one form field, also when it sits under "profile". */
export function fieldError(error: unknown, field: string): string | undefined {
  if (!(error instanceof ApiError)) return undefined;
  const nested = error.errors.profile as Record<string, unknown> | undefined;
  const detail = error.errors[field] ?? nested?.[field];
  const first = Array.isArray(detail) ? detail[0] : detail;
  return first ? String(first) : undefined;
}

export const tokens = {
  get access() {
    return localStorage.getItem(ACCESS_KEY);
  },
  get refresh() {
    return localStorage.getItem(REFRESH_KEY);
  },
  set(access: string, refresh: string) {
    localStorage.setItem(ACCESS_KEY, access);
    localStorage.setItem(REFRESH_KEY, refresh);
  },
  clear() {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  },
};

/** Whose token this is; null when it cannot be read. */
export function tokenUser(token: string | null): string | null {
  try {
    const claims = JSON.parse(atob(token!.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))) as { user_id?: unknown };
    return claims.user_id == null ? null : String(claims.user_id);
  } catch {
    return null;
  }
}

/** The storage key other tabs watch to notice a sign-out or a new account. */
export const SESSION_KEY = REFRESH_KEY;

let onAuthFailure: (() => void) | null = null;
/** AuthContext registers itself here so a dead refresh token logs the user out. */
export function setAuthFailureHandler(handler: (() => void) | null) {
  onAuthFailure = handler;
}

/** fetch() that records whether the API can be reached. */
async function reach(url: string, init: RequestInit): Promise<Response> {
  try {
    const response = await fetch(url, init);
    setReachable(true);
    return response;
  } catch (error) {
    if (!(error instanceof DOMException && error.name === "AbortError")) setReachable(false);
    throw error;
  }
}

/** "rejected" signs the user out; "unreachable" keeps them signed in. */
type Refresh = "ok" | "rejected" | "unreachable";

let refreshing: Promise<Refresh> | null = null;

/** Tabs share the stored tokens, and a refresh token works only once. */
function acrossTabs<T>(work: () => Promise<T>): Promise<T> {
  return navigator.locks ? (navigator.locks.request("trailhunt-refresh", work) as Promise<T>) : work();
}

/**
 * One refresh at a time, shared by every request that hit a 401. `used` is the
 * access token that was refused: when the stored one differs, another request or
 * tab has already refreshed it.
 */
function refreshAccessToken(used: string | null): Promise<Refresh> {
  refreshing ??= acrossTabs(async (): Promise<Refresh> => {
    const refresh = tokens.refresh;
    if (!refresh) return "rejected";
    /** Signed out or switched account meanwhile: never repeat the request as someone else. */
    const replaced = (): Refresh =>
      tokens.refresh && tokenUser(tokens.access) === tokenUser(used) ? "ok" : "unreachable";
    if (tokens.access !== used) return replaced();
    try {
      const response = await reach(`${API_BASE}/api/token/refresh/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh }),
      });
      // Browsers without locks: another tab may have used this token first.
      if (tokens.refresh !== refresh) return replaced();
      if (response.status === 400 || response.status === 401) return "rejected";
      if (!response.ok) return "unreachable";
      const data = await response.json();
      if (!data?.access || tokens.refresh !== refresh) return "unreachable";
      localStorage.setItem(ACCESS_KEY, data.access);
      if (data.refresh) localStorage.setItem(REFRESH_KEY, data.refresh);
      return "ok";
    } catch {
      return "unreachable";
    }
  }).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  /** FormData bodies are passed through untouched. */
  formData?: FormData;
  auth?: boolean;
  /** Finish even when the page is closed meanwhile. */
  keepalive?: boolean;
}

/** Fetch with the access token, refreshing it once on a 401. */
async function send(path: string, options: RequestOptions): Promise<Response> {
  const { method = "GET", body, formData, auth = true, keepalive } = options;

  const doFetch = () =>
    reach(`${API_BASE}${path}`, {
      method,
      ...(keepalive ? { keepalive } : {}),
      headers: {
        ...(auth && tokens.access ? { Authorization: `Bearer ${tokens.access}` } : {}),
        ...(!formData && body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: formData ?? (body !== undefined ? JSON.stringify(body) : undefined),
    });

  const used = tokens.access;
  let response = await doFetch();

  // One refresh + retry when the access token expired.
  if (response.status === 401 && auth && tokens.refresh) {
    const refreshed = await refreshAccessToken(used);
    if (refreshed === "ok") {
      response = await doFetch();
    } else if (refreshed === "rejected") {
      tokens.clear();
      onAuthFailure?.();
    } else {
      throw new TypeError("Could not reach the server");
    }
  }

  return response;
}

/** GET a file through the API. */
export async function apiBlob(path: string): Promise<Blob> {
  const response = await send(path, {});
  if (!response.ok) throw new ApiError(response.status, `Download failed (${response.status})`);
  return response.blob();
}

export async function api<T = unknown>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await send(path, options);

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: Record<string, unknown> = {};
  try {
    payload = (await response.json()) as Record<string, unknown>;
  } catch {
    // A Wi-Fi login page or a broken proxy answers 200 with HTML: that is not the API.
    if (response.ok) throw new TypeError("Unexpected answer from the server");
  }

  if (!response.ok) {
    const message =
      typeof payload.message === "string" && payload.message
        ? payload.message
        : `Request failed (${response.status})`;
    throw new ApiError(response.status, message, (payload.errors as Record<string, unknown>) ?? {});
  }

  return payload as T;
}

/** Envelope returned by every list endpoint (core.pagination). */
export interface Page<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
  next: string | null;
  previous: string | null;
}

/** Public identity of a user (display fields only — never email/phone). */
export interface Identity {
  user_id: number;
  display_name: string;
  avatar_url: string | null;
}

/** Every page of a list, as one page: for pickers and lists shown whole. */
export async function allPages<T>(path: string): Promise<Page<T>> {
  const at = (page: number) => api<Page<T>>(`${path}${path.includes("?") ? "&" : "?"}page_size=100&page=${page}`);
  const first = await at(1);
  const rest = await Promise.all(Array.from({ length: Math.max(0, first.pages - 1) }, (_, index) => at(index + 2)));
  return { ...first, items: [first, ...rest].flatMap((page) => page.items), pages: 1, next: null };
}

export function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && `${value}`.length > 0) {
      search.set(key, `${value}`);
    }
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}
