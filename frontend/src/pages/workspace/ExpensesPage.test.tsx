import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { tokens } from "../../api/client";
import { AuthProvider } from "../../auth/AuthContext";
import { ToastProvider } from "../../components/Toast";
import { fakeFetch, json, me } from "../../test/fakes";
import { ExpensesPage } from "./ExpensesPage";

const person = (id: number, name: string) => ({ user_id: id, display_name: name, avatar_url: null, role: "PARTICIPANT" });
const crew = [person(1, "Asha"), person(2, "Bina"), person(3, "Chand")];
const expense = (id: number, description: string, amount: string) => ({
  id,
  description,
  amount,
  currency: "INR",
  category: "FOOD",
  split_type: "EQUAL",
  notes: "",
  paid_by: crew[0],
  created_by: crew[0],
  created_at: "2030-01-01T10:00:00Z",
  shares: crew.map((member) => ({ member, amount: "10.00", weight: 1 })),
});
const page = (items: unknown[]) => ({ items, page: 1, page_size: 20, total: items.length, pages: 1, next: null, previous: null });

function show(transfers: unknown[]) {
  Element.prototype.scrollIntoView = vi.fn();
  tokens.set("a", "r");
  const fetch = fakeFetch((url, init) => {
    if (init.method === "POST") return json(201, {});
    if (url.includes("/users/me/")) return json(200, me(1, "Asha"));
    if (url.includes("/balances/")) return json(200, { balances: [], suggested_transfers: transfers });
    if (url.includes("/members/")) return json(200, page(crew));
    if (url.includes("/settlements/")) return json(200, page([]));
    if (url.includes("/expenses/?")) return json(200, page([expense(1, "Dinner", "30.00"), expense(2, "Taxi", "90.00")]));
    if (url.endsWith("/expenses/")) return json(200, page([expense(1, "Dinner", "30.00"), expense(2, "Taxi", "90.00")]));
    return json(404, { message: url });
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthProvider>
        <ToastProvider>
          <MemoryRouter>
            <Routes>
              <Route element={<Outlet context={{ slug: "kk", trek: { is_host: true, is_platform_admin: false, my_role: "HOST" } }} />}>
                <Route path="/" element={<ExpensesPage />} />
              </Route>
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return fetch;
}

describe("expenses", () => {
  it("shows the second expense when it is edited right after the first", async () => {
    show([]);
    const edit = await screen.findAllByRole("button", { name: /edit/i });
    fireEvent.click(edit[0]);
    const amount = async () => ((await screen.findByLabelText("Amount")) as HTMLInputElement).value;
    expect(await amount()).toBe("30.00");
    fireEvent.click(screen.getAllByRole("button", { name: /edit/i })[1]);
    await waitFor(async () => expect(await amount()).toBe("90.00"));
  });

  it("lets a host record what one person paid another", async () => {
    const fetch = show([
      { from_user_id: 2, from_user: "Bina", to_user_id: 3, to_user: "Chand", amount: "45.50", currency: "INR" },
    ]);
    fireEvent.click((await screen.findAllByRole("button", { name: /mark.*paid/i }))[0]);
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Record payment" }));
    await waitFor(() => expect(fetch.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true));
    const [, init] = fetch.mock.calls.find(([, options]) => options?.method === "POST")!;
    expect(JSON.parse(init!.body as string)).toMatchObject({ from_user: 2, to_user: 3, amount: "45.50" });
  });
});
