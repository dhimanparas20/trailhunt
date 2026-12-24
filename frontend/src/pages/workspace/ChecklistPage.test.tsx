import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { ToastProvider } from "../../components/Toast";
import { openOffline, pendingTicks } from "../../lib/offline";
import { fakeFetch, json, me, setOnLine } from "../../test/fakes";
import { ChecklistPage } from "./ChecklistPage";

const item = { id: 1, name: "Torch", category: "GEAR", notes: "", member_specific: false, checked: false };
const checklist = { items: [item], progress: { packed: 0, total: 1 }, general_items: [] };
const empty = { items: [] };

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter>
          <Routes>
            <Route element={<Outlet context={{ slug: "kk", trek: { is_host: false, is_platform_admin: false } }} />}>
              <Route path="/" element={<ChecklistPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

const api = (url: string) =>
  json(200, url.includes("/checklist/") ? { ...checklist, items: url.includes("group_by") ? [{ category: "GEAR", items: [item], packed: 0, total: 1 }] : [item] } : empty);

describe("ticking the packing list", () => {
  it("keeps a tick made without signal and shows it at once", async () => {
    openOffline(me(1));
    fakeFetch(api);
    show();
    const box = await screen.findByRole("button", { name: "Pack Torch" });

    setOnLine(false);
    fakeFetch(() => Promise.reject(new TypeError("Failed to fetch")));
    fireEvent.click(box);

    await screen.findByRole("button", { name: "Unpack Torch" });
    expect(pendingTicks()).toEqual([{ slug: "kk", kind: "item", id: 1, value: true }]);
  });

  it("sends it straight away with a signal", async () => {
    openOffline(me(1));
    const fetch = fakeFetch(api);
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Pack Torch" }));

    await waitFor(() =>
      expect(fetch.mock.calls.some(([url, init]) => url.endsWith("/checklist/1/") && init?.method === "PATCH")).toBe(true),
    );
    expect(pendingTicks()).toEqual([]);
  });
});
