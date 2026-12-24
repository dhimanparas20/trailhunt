import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

import { wipeOffline } from "../lib/offline";
import { setReachable } from "../lib/network";

afterEach(() => {
  cleanup();
  wipeOffline();
  setReachable(true);
  localStorage.clear();
  sessionStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});
