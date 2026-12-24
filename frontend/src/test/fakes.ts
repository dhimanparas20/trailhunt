import { vi } from "vitest";

import type { Me } from "../api/auth";

export const me = (id: number, name = `user ${id}`): Me =>
  ({
    id,
    email: `${name.replace(" ", "")}@example.test`,
    first_name: name,
    last_name: "",
    profile: { display_name: name, avatar_url: null, phone: "0000000000", blood_group: "O+", medical_notes: "private" },
  }) as unknown as Me;

export const json = (status: number, body: unknown = {}) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

/** Replaces fetch; the handler sees each request's URL and options. */
export function fakeFetch(handler: (url: string, init: RequestInit) => Response | Promise<Response>) {
  const mock = vi.fn(async (url: string, init: RequestInit = {}) => handler(url, init));
  vi.stubGlobal("fetch", mock);
  return mock;
}

export function setOnLine(value: boolean) {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(value);
}
