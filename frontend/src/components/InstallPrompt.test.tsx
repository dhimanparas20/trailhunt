import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { chromeLink, listenForInstall } from "../lib/install";
import { InstallPrompt } from "./InstallPrompt";

const PIXEL = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36";
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1";
const LAPTOP = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36";

listenForInstall();

async function visit(ua: string, { path = "/", standalone = false } = {}) {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(ua);
  vi.stubGlobal("matchMedia", () => ({ matches: standalone }));
  const view = render(
    <MemoryRouter initialEntries={[path]}>
      <InstallPrompt />
    </MemoryRouter>,
  );
  await act(async () => {});
  return view;
}
const dialog = () => screen.queryByRole("dialog", { name: "Install TrailHunt" });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

function offer(outcome: "accepted" | "dismissed") {
  const event = Object.assign(new Event("beforeinstallprompt", { cancelable: true }), {
    prompt: vi.fn(() => Promise.resolve()),
    userChoice: Promise.resolve({ outcome }),
  });
  act(() => void window.dispatchEvent(event));
  return event;
}

describe("install prompt", () => {
  it("waits for Android's offer, then installs with one tap", async () => {
    await visit(PIXEL);
    expect(dialog()).toBeNull();
    const event = offer("accepted");
    expect(event.defaultPrevented).toBe(true);
    expect(dialog()).toBeTruthy();
    press("Install");
    await waitFor(() => expect(dialog()).toBeNull());
    expect(event.prompt).toHaveBeenCalledOnce();
  });

  it("does not interrupt somebody who is typing", async () => {
    await visit(PIXEL);
    vi.useFakeTimers();
    const field = document.body.appendChild(document.createElement("input"));
    field.focus();
    offer("accepted");
    expect(dialog()).toBeNull();
    field.remove();
    act(() => void vi.advanceTimersByTime(2000));
    expect(dialog()).toBeTruthy();
  });

  it("asks again on the next Android visit, not on the next page", async () => {
    const first = await visit(PIXEL);
    offer("dismissed");
    press("Not now");
    first.unmount();
    const second = await visit(PIXEL);
    offer("dismissed");
    expect(dialog()).toBeNull();
    second.unmount();
    sessionStorage.clear(); // a new visit
    await visit(PIXEL);
    expect(dialog()).toBeTruthy();
  });

  it("explains the Share menu on iPhone and then waits a week", async () => {
    const first = await visit(IPHONE);
    expect(screen.getByText("Add to Home Screen")).toBeTruthy();
    press("Close");
    first.unmount();
    sessionStorage.clear();
    const second = await visit(IPHONE);
    expect(dialog()).toBeNull();
    second.unmount();
    vi.spyOn(Date, "now").mockReturnValue(Date.now() + 8 * 24 * 60 * 60 * 1000);
    await visit(IPHONE);
    expect(dialog()).toBeTruthy();
  });

  it("sends people out of an in-app browser first", async () => {
    await visit(`${PIXEL} Instagram 350.0.0.0`);
    expect(screen.getByRole("button", { name: "Open in Chrome" })).toBeTruthy();
    expect(chromeLink()).toMatch(/^intent:\/\/localhost.*package=com\.android\.chrome;end$/);
  });

  it.each([
    ["a computer", LAPTOP, {}],
    ["the installed app", PIXEL, { standalone: true }],
    ["the admin panel", PIXEL, { path: "/admin/login" }],
  ])("stays away from %s", async (_name, ua, options) => {
    await visit(ua, options);
    offer("accepted");
    expect(dialog()).toBeNull();
  });

  it("leaves the browser's own install button alone on a computer", async () => {
    await visit(LAPTOP);
    expect(offer("accepted").defaultPrevented).toBe(false);
  });
});
