import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import * as notificationApi from "../api/notifications";
import { NotificationsCard } from "./NotificationsCard";

vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user: { id: 1 } }) }));
vi.mock("./Toast", () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock("../lib/notifications", () => ({
  getPushState: () => Promise.resolve({ supported: false }),
  enablePush: vi.fn(),
  disablePush: vi.fn(),
  showTestNotification: vi.fn(),
}));
vi.mock("../api/notifications");

const settings: notificationApi.NotificationSettings = {
  master: true,
  events: { chat_message: true },
  email_master: true,
  email_events: { chat_message: false },
  email_available: true,
  email_verified: false,
  groups: { connection: [], host: ["chat_message"], participant: [] },
  labels: { chat_message: "Chat" },
};

function open(value = settings) {
  vi.mocked(notificationApi.getNotificationSettings).mockResolvedValue(value);
  vi.mocked(notificationApi.patchNotificationSettings).mockResolvedValue(value);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NotificationsCard />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("notification settings", () => {
  it("has a push and an email toggle per row, saved separately", async () => {
    open();
    const email = await screen.findByRole("switch", { name: "Chat: email alert" });
    expect(email.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(email);
    await waitFor(() =>
      expect(notificationApi.patchNotificationSettings).toHaveBeenCalledWith({ email: { chat_message: true } }),
    );
    await waitFor(() => expect(screen.getByRole("switch", { name: "Chat: push notification" })).toHaveProperty("disabled", false));
    fireEvent.click(screen.getByRole("switch", { name: "Chat: push notification" }));
    await waitFor(() => expect(notificationApi.patchNotificationSettings).toHaveBeenCalledWith({ chat_message: false }));
    expect(screen.getByRole("link", { name: "Verify your email" })).toBeTruthy();
    expect(screen.queryByText("Check your spam folder too.")).toBeNull();
  });

  it("points to the spam folder once emails can arrive", async () => {
    open({ ...settings, email_verified: true });
    expect(await screen.findByText("Check your spam folder too.")).toBeTruthy();
  });

  it("switches the email column off on a server without email", async () => {
    open({ ...settings, email_available: false });
    const email = await screen.findByRole("switch", { name: "Chat: email alert" });
    await waitFor(() => expect(email).toHaveProperty("disabled", true));
    expect(screen.getByRole("switch", { name: "Chat: push notification" })).toHaveProperty("disabled", false);
    expect(screen.getByText(/not available on this server/)).toBeTruthy();
  });
});
