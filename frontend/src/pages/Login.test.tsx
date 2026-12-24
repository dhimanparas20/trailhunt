import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client";
import { Login } from "./Login";

const login = vi.fn();
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ login }) }));
vi.mock("../components/GoogleButton", () => ({ GoogleButton: () => null }));

function submit(email: string, password: string) {
  render(
    <MemoryRouter initialEntries={["/login"]}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/dashboard" element={<p>my trips</p>} />
      </Routes>
    </MemoryRouter>,
  );
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByPlaceholderText("••••••••"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("sign in form", () => {
  it("trims the email and goes to my trips", async () => {
    login.mockResolvedValueOnce(undefined);
    submit("  a@example.test ", "pw");
    expect(await screen.findByText("my trips")).toBeTruthy();
    expect(login).toHaveBeenCalledWith("a@example.test", "pw");
  });

  it("shows the API's message when refused", async () => {
    login.mockRejectedValueOnce(new ApiError(401, "Wrong email or password"));
    submit("a@example.test", "bad");
    expect(await screen.findByText("Wrong email or password")).toBeTruthy();
  });
});
