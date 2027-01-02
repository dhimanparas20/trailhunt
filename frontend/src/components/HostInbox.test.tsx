import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { fakeFetch, json } from "../test/fakes";
import { HostInbox } from "./HostInbox";

const toast = { success: vi.fn(), error: vi.fn() };
vi.mock("./Toast", () => ({ useToast: () => toast }));

const request = (id: number, extra = {}) => ({
  id,
  user_id: id,
  display_name: `Guest ${id}`,
  avatar_url: null,
  message: "",
  share_health_info: false,
  personal: null,
  status: "PENDING",
  decided_note: "",
  created_at: "2027-01-01T10:00:00Z",
  decided_at: null,
  trek_title: `Trip ${id}`,
  trek_slug: `trip-${id}`,
  trek_is_listed: true,
  was_removed: false,
  trek_is_full: false,
  ...extra,
});
const question = (kind: string, id: number) => ({
  kind,
  id,
  trek_slug: "trip-1",
  trek_title: "Trip 1",
  user_id: 9,
  display_name: `Asker ${id}`,
  avatar_url: null,
  body: "Is it cold?",
  created_at: "2027-01-01T10:00:00Z",
});

function open(requests: object[], questions: object[] = []) {
  const body = { requests, requests_total: requests.length, questions, questions_total: questions.length };
  const fetch = fakeFetch((url) => json(200, url.endsWith("/host-inbox/") ? body : request(1, { status: "APPROVED" })));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <HostInbox />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const sent = () =>
    fetch.mock.calls
      .filter(([, init]) => init?.method && init.method !== "GET")
      .map(([url, init]) => [init!.method, url.replace("http://api.test/api/v1", ""), JSON.parse(String(init!.body))]);
  return { sent };
}

describe("host inbox", () => {
  it("decides each request on its own trip, with the note", async () => {
    const { sent } = open([request(1), request(2)]);
    expect(await screen.findByText("Join requests (2)")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Trip 2" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Note for Guest 2"), { target: { value: "Welcome" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[1]);
    await waitFor(() =>
      expect(sent()).toEqual([["POST", "/treks/trip-2/join-requests/2/decide/", { action: "approve", note: "Welcome" }]]),
    );
  });

  it("cannot approve from the waitlist of a full trip, only reject", async () => {
    open([request(1, { status: "WAITLISTED", trek_is_full: true })]);
    expect(await screen.findByRole("button", { name: "Approve" })).toHaveProperty("disabled", true);
    expect(screen.getByRole("button", { name: "Reject" })).toHaveProperty("disabled", false);
  });

  it("answers both kinds of question in the right place", async () => {
    const { sent } = open([], [question("TRIP", 5), question("JOINING", 6)]);
    for (const name of ["Answer Asker 5", "Answer Asker 6"]) {
      const input = await screen.findByLabelText(name);
      fireEvent.change(input, { target: { value: " Yes " } });
      fireEvent.submit(input.closest("form")!);
    }
    await waitFor(() =>
      expect(sent()).toEqual([
        ["POST", "/treks/trip-1/questions/5/replies/", { body: "Yes" }],
        ["PATCH", "/treks/trip-1/inquiries/6/reply/", { host_reply: "Yes" }],
      ]),
    );
  });

  it("folds a long list", async () => {
    open([1, 2, 3, 4, 5].map((id) => request(id)));
    fireEvent.click(await screen.findByRole("button", { name: "Show all 5" }));
    expect(screen.getAllByRole("button", { name: "Approve" })).toHaveLength(5);
  });

  it("says where requests will show up when nothing waits", async () => {
    open([]);
    expect(await screen.findByText(/Nothing is waiting for you/)).toBeTruthy();
  });
});
