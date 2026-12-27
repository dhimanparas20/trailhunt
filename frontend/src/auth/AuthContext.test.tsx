import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";

import { tokens } from "../api/client";
import { OFFLINE_KEY, openOffline, pendingTicks, queueTick, savedMe } from "../lib/offline";
import { fakeFetch, json, me } from "../test/fakes";
import { AuthProvider, useAuth } from "./AuthContext";

function Who() {
  const { user, ready, offlineSession, login, logout } = useAuth();
  if (!ready) return <p>loading</p>;
  return (
    <>
      <p>
        {user?.profile.display_name ?? "nobody"} {offlineSession ? "(saved)" : ""}
      </p>
      <button onClick={() => void login("b@example.test", "x")}>in</button>
      <button onClick={logout}>out</button>
    </>
  );
}

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthProvider>
        <Who />
      </AuthProvider>
    </QueryClientProvider>,
  );

describe("the offline copy and sign-in", () => {
  it("starts from the saved identity without signal", async () => {
    openOffline(me(1, "Asha"));
    tokens.set("a", "r");
    fakeFetch(() => Promise.reject(new TypeError("Failed to fetch")));
    show();
    expect(await screen.findByText("Asha (saved)")).toBeTruthy();
  });

  it("is wiped by logout", async () => {
    tokens.set("a", "r");
    fakeFetch(() => json(200, me(1, "Asha")));
    show();
    fireEvent.click(await screen.findByText("out"));
    expect(localStorage.getItem(OFFLINE_KEY)).toBeNull();
    expect(tokens.access).toBeNull();
  });

  it("ends the session on the server too, and signs out even if that fails", async () => {
    tokens.set("a", "r");
    const fetch = fakeFetch((url) => (url.endsWith("/auth/logout/") ? Promise.reject(new TypeError("offline")) : json(200, me(1, "Asha"))));
    show();
    fireEvent.click(await screen.findByText("out"));
    expect(await screen.findByText("nobody")).toBeTruthy();
    await waitFor(() => expect(fetch.mock.calls.some(([url]) => url.endsWith("/auth/logout/"))).toBe(true));
    const [, init] = fetch.mock.calls.find(([url]) => url.endsWith("/auth/logout/"))!;
    expect(JSON.parse(init!.body as string)).toMatchObject({ refresh: "r" });
  });

  it("follows a sign-out in another tab", async () => {
    tokens.set("a", "r");
    fakeFetch(() => json(200, me(1, "Asha")));
    show();
    await screen.findByText("Asha");
    tokens.clear();
    act(() => void window.dispatchEvent(new StorageEvent("storage", { key: "trailhunt_refresh" })));
    expect(await screen.findByText("nobody")).toBeTruthy();
  });

  it.each([
    ["keeps unsent ticks for the same person after the session expired", 1, 1],
    ["drops them for somebody else", 2, 0],
  ])("%s", async (_name, id, left) => {
    openOffline(me(1, "Asha"));
    queueTick({ slug: "kk", kind: "item", id: 5, value: true });
    tokens.set("a", "dead");
    fakeFetch(() => json(401));
    show();
    await screen.findByText("nobody");
    expect(savedMe()).toBeNull();

    fakeFetch((url) => json(200, url.endsWith("/api/token/") ? { access: "a", refresh: "r" } : me(id, "Back")));
    fireEvent.click(screen.getByText("in"));
    await screen.findByText("Back");
    expect(pendingTicks()).toHaveLength(left);
  });

  it("is wiped when nobody is signed in any more", async () => {
    openOffline(me(1));
    show();
    await screen.findByText("nobody");
    expect(savedMe()).toBeNull();
  });

  it("is wiped when the session has ended", async () => {
    openOffline(me(1));
    tokens.set("a", "dead");
    fakeFetch(() => json(401));
    show();
    await screen.findByText("nobody");
    expect(localStorage.getItem(OFFLINE_KEY)).toBeNull();
  });

  it("is replaced when another account signs in", async () => {
    openOffline(me(1, "Asha"));
    show();
    fakeFetch((url) => json(200, url.endsWith("/api/token/") ? { access: "a", refresh: "r" } : me(2, "Bina")));
    fireEvent.click(await screen.findByText("in"));
    await screen.findByText("Bina");
    expect(savedMe()?.id).toBe(2);
  });
});
