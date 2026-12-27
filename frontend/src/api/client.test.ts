import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeFetch, json } from "../test/fakes";
import { isOnline } from "../lib/network";
import { allPages, api, ApiError, apiBlob, fieldError, query, setAuthFailureHandler, tokens } from "./client";
import { updateDay, uploadFile } from "./content";

const bearer = (init: RequestInit) => (init.headers as Record<string, string>).Authorization;

afterEach(() => setAuthFailureHandler(null));

describe("token refresh", () => {
  it("refreshes once for several requests that expired together", async () => {
    tokens.set("old", "refresh-1");
    const fetch = fakeFetch((url, init) => {
      if (url.endsWith("/api/token/refresh/")) return json(200, { access: "new", refresh: "refresh-2" });
      return bearer(init) === "Bearer new" ? json(200, { ok: true }) : json(401);
    });

    await Promise.all([api("/a"), api("/b"), api("/c")]);

    expect(fetch.mock.calls.filter(([url]) => url.endsWith("/refresh/"))).toHaveLength(1);
    expect(tokens.refresh).toBe("refresh-2");
  });

  it("signs out when the refresh token is rejected", async () => {
    tokens.set("old", "dead");
    const signedOut = vi.fn();
    setAuthFailureHandler(signedOut);
    fakeFetch(() => json(401, { message: "Expired" }));

    await expect(api("/a")).rejects.toMatchObject({ status: 401 });

    expect(signedOut).toHaveBeenCalledOnce();
    expect(tokens.access).toBeNull();
    expect(tokens.refresh).toBeNull();
  });

  it.each([
    ["the server is down", () => json(502)],
    ["the signal drops", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("stays signed in when %s during a refresh", async (_name, refresh) => {
    tokens.set("old", "good");
    const signedOut = vi.fn();
    setAuthFailureHandler(signedOut);
    fakeFetch((url) => (url.endsWith("/refresh/") ? refresh() : json(401)));

    await expect(api("/a")).rejects.toBeInstanceOf(TypeError);

    expect(signedOut).not.toHaveBeenCalled();
    expect(tokens.refresh).toBe("good");
  });

  it("uses the tokens another tab refreshed first", async () => {
    const token = (user: number, n: number) => `x.${btoa(JSON.stringify({ user_id: user, n }))}.x`;
    tokens.set(token(1, 1), "refresh-1");
    const signedOut = vi.fn();
    setAuthFailureHandler(signedOut);
    fakeFetch((url, init) => {
      if (url.endsWith("/refresh/")) {
        tokens.set(token(1, 2), "refresh-2");
        return json(401);
      }
      return bearer(init) === `Bearer ${token(1, 2)}` ? json(200, { ok: true }) : json(401);
    });

    await expect(api("/a")).resolves.toEqual({ ok: true });
    expect(signedOut).not.toHaveBeenCalled();
    expect(tokens.refresh).toBe("refresh-2");
  });

  it("does not repeat a request as the account another tab signed in with", async () => {
    const token = (user: number) => `x.${btoa(JSON.stringify({ user_id: user }))}.x`;
    tokens.set(token(1), "refresh-1");
    const fetch = fakeFetch((url) => {
      if (url.endsWith("/refresh/")) tokens.set(token(2), "refresh-2");
      return json(401);
    });

    await expect(api("/a", { method: "POST", body: {} })).rejects.toBeInstanceOf(TypeError);
    expect(fetch.mock.calls.filter(([url]) => url.endsWith("/a"))).toHaveLength(1);
    expect(tokens.refresh).toBe("refresh-2");
  });

  it("does not restore a session that ended while refreshing", async () => {
    tokens.set("old", "good");
    fakeFetch((url) => {
      if (!url.endsWith("/refresh/")) return json(401);
      tokens.clear();
      return json(200, { access: "new" });
    });

    await expect(api("/a")).rejects.toBeTruthy();
    expect(tokens.access).toBeNull();
  });
});

describe("requests", () => {
  it("marks the API unreachable on a network error and reachable again after", async () => {
    fakeFetch(() => Promise.reject(new TypeError("Failed to fetch")));
    await expect(api("/a")).rejects.toBeInstanceOf(TypeError);
    expect(isOnline()).toBe(false);

    fakeFetch(() => json(200));
    await api("/a");
    expect(isOnline()).toBe(true);
  });

  it("carries the API's message and field errors", async () => {
    fakeFetch(() => json(400, { message: "Check the form", errors: { profile: { phone: ["Too short"] } } }));
    const error = await api("/a", { method: "POST", body: {} }).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).message).toBe("Check the form");
    expect(fieldError(error, "phone")).toBe("Too short");
    expect(fieldError(error, "email")).toBeUndefined();
  });

  it("returns nothing for 204 and throws for a failed download", async () => {
    fakeFetch(() => json(204));
    await expect(api("/a", { method: "DELETE" })).resolves.toBeUndefined();
    fakeFetch(() => json(404));
    await expect(apiBlob("/file")).rejects.toMatchObject({ status: 404 });
  });

  it("treats a Wi-Fi login page as no connection", async () => {
    fakeFetch(() => new Response("<html>", { status: 200 }));
    await expect(api("/a")).rejects.toBeInstanceOf(TypeError);
  });

  it("collects every page of a list", async () => {
    fakeFetch((url) => {
      const page = Number(new URL(url).searchParams.get("page"));
      return json(200, { items: [page], page, pages: 3, total: 3 });
    });
    await expect(allPages("/list/")).resolves.toMatchObject({ items: [1, 2, 3], pages: 1 });
  });

  it("builds query strings without empty values", () => {
    expect(query({ q: "snow peak", page: 2, sort: "", state: undefined, x: null })).toBe("?q=snow+peak&page=2");
    expect(query({})).toBe("");
  });
});

describe("form data", () => {
  it("sends an upload as FormData and lets the browser set the content type", async () => {
    const fetch = fakeFetch(() => json(201));
    await uploadFile("trip", "Plan", new File(["# day 1"], "plan.md"));

    const init = fetch.mock.calls[0][1]!;
    const body = init.body as FormData;
    expect(body.get("title")).toBe("Plan");
    expect((body.get("file") as File).name).toBe("plan.md");
    expect(init.headers).not.toHaveProperty("Content-Type");
  });

  it("switches an itinerary day to FormData only when there is an image", async () => {
    const fetch = fakeFetch(() => json(200));
    await updateDay("trip", 1, { title: "Summit" });
    expect(fetch.mock.calls[0][1]!.body).toBe('{"title":"Summit"}');

    await updateDay("trip", 1, { title: "Summit" }, new File(["x"], "a.jpg"));
    const body = fetch.mock.calls[1][1]!.body as FormData;
    expect(body.get("title")).toBe("Summit");
    expect(body.get("image")).toBeTruthy();
  });
});
