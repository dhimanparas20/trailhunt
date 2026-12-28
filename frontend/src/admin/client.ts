/**
 * The admin panel's own API client. Its session is separate from the site's:
 * another token, another storage key, another Authorization scheme.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { API_BASE, ApiError, query, type Page } from "../api/client";
import { useToast } from "../components/Toast";
import { dontCountMe } from "../lib/visits";

const TOKEN_KEY = "trailhunt_admin";

let onSignedOut: () => void = () => {};
export function setSignedOutHandler(handler: () => void) {
  onSignedOut = handler;
}

export const adminToken = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export async function adminApi<T>(path: string, body?: Record<string, unknown>): Promise<T> {
  const token = adminToken.get();
  const response = await fetch(`${API_BASE}/api/v1/admin/${path}`, {
    method: body ? "POST" : "GET",
    headers: {
      ...(token ? { Authorization: `Panel ${token}` } : {}),
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 204) return undefined as T;
  const payload = (await response.json().catch(() => ({}))) as { message?: string; errors?: Record<string, unknown> };
  if (!response.ok) {
    if (response.status === 401 && token) {
      adminToken.clear();
      onSignedOut();
    }
    throw new ApiError(response.status, payload.message || `Request failed (${response.status})`, payload.errors ?? {});
  }
  return payload as T;
}

export async function signIn(email: string, password: string): Promise<void> {
  const { token } = await adminApi<{ token: string }>("login/", { email, password });
  adminToken.set(token);
  dontCountMe();
}

export type Params = Record<string, string | number | boolean | undefined | null>;

/** One admin GET. `every` refreshes it while the tab is visible. */
export function useAdmin<T>(path: string, params: Params = {}, every?: number) {
  const result = useQuery({
    queryKey: ["admin", path, params],
    queryFn: async () => ({ path, answer: await adminApi<T>(`${path}${query(params)}`) }),
    // Another filter keeps the old rows until the new ones are here; another
    // person or trip must never show the previous one.
    placeholderData: (previous) => (previous?.path === path ? previous : undefined),
    refetchInterval: every,
  });
  const { isError, isFetching, refetch } = result;
  return { data: result.data?.answer, isError, isFetching, refetch };
}

/** Run an action, say how it went, and refresh what is on screen. */
export function useAction(path: string) {
  const toast = useToast();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { action: string; [key: string]: unknown }) => adminApi<{ message: string }>(path, body),
    onSuccess: ({ message }) => toast.success(message),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not reach the server."),
    onSettled: () => client.invalidateQueries({ queryKey: ["admin"] }),
  });
}

/* ----------------------------------- CSV ---------------------------------- */

type Cell = string | number | boolean | null | undefined;

/** A cell that starts like a formula gets an apostrophe, so a sheet won't run it. */
function csvCell(value: Cell): string {
  let text = value == null ? "" : String(value);
  if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

export function toCsv(head: string[], rows: Cell[][]): string {
  return "\uFEFF" + [head, ...rows].map((row) => row.map(csvCell).join(",")).join("\r\n");
}

export function saveCsv(name: string, head: string[], rows: Cell[][]) {
  const url = URL.createObjectURL(new Blob([toCsv(head, rows)], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `trailhunt-${name}-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Up to 1,000 rows of a list, for an export. */
export async function everyRow<T>(path: string, params: Params): Promise<T[]> {
  const rows: T[] = [];
  for (let page = 1; page <= 10; page += 1) {
    const answer = await adminApi<Page<T>>(`${path}${query({ ...params, page, page_size: 100 })}`);
    rows.push(...answer.items);
    if (page >= answer.pages) break;
  }
  return rows;
}
