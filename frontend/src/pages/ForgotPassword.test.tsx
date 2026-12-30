import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as accountApi from "../api/account";
import { ApiError } from "../api/client";
import { ForgotPassword } from "./ForgotPassword";

const toast = { success: vi.fn(), error: vi.fn() };
const logout = vi.fn();
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ logout }) }));
vi.mock("../components/Toast", () => ({ useToast: () => toast }));
vi.mock("../api/account");

function open() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/forgot-password"]}>
        <Routes>
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/login" element={<p>sign in page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: " a@example.test " } });
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
}

function fillCode() {
  fireEvent.change(screen.getByLabelText("6-digit code"), { target: { value: "123456" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "Fresh-Trail-9182" } });
  fireEvent.change(screen.getByLabelText("New password again"), { target: { value: "Fresh-Trail-9182" } });
  fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
}

describe("password reset", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(accountApi.requestPasswordReset).mockResolvedValue({ message: "Sent", retry_after: 60 });
  });

  it("asks for a code, waits before resending, then signs out and goes to sign in", async () => {
    vi.mocked(accountApi.confirmPasswordReset).mockResolvedValue({ message: "Password updated." });
    open();
    expect(await screen.findByLabelText("6-digit code")).toBeTruthy();
    expect(screen.getByText("Check your spam folder too.")).toBeTruthy();
    expect(accountApi.requestPasswordReset).toHaveBeenCalledWith("a@example.test");
    expect(screen.getByRole("button", { name: "Resend in 60s" })).toHaveProperty("disabled", true);
    fillCode();
    expect(await screen.findByText("sign in page")).toBeTruthy();
    expect(logout).toHaveBeenCalled();
  });

  it("shows a wrong code under the field", async () => {
    vi.mocked(accountApi.confirmPasswordReset).mockRejectedValue(
      new ApiError(400, "code: nope", { code: ["That code is wrong or has expired."] }),
    );
    open();
    await screen.findByLabelText("6-digit code");
    fillCode();
    expect(await screen.findByText("That code is wrong or has expired.")).toBeTruthy();
    expect(logout).not.toHaveBeenCalled();
  });

  it("says so when the server has no email", async () => {
    vi.mocked(accountApi.requestPasswordReset).mockRejectedValue(new ApiError(503, "Email is not available on this server."));
    open();
    expect((await screen.findByRole("alert")).textContent).toContain("not available");
  });
});
