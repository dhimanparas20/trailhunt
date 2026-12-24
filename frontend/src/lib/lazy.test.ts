import { describe, expect, it, vi } from "vitest";

import { setOnLine } from "../test/fakes";
import { loadChunk } from "./lazy";

const missing = () => Promise.reject(new TypeError("Failed to fetch dynamically imported module"));

describe("a chunk that is gone after a deploy", () => {
  it("reloads once, then lets the error show", async () => {
    const reload = vi.fn();
    void loadChunk(missing, reload);
    await vi.waitFor(() => expect(reload).toHaveBeenCalledOnce());

    await expect(loadChunk(missing, reload)).rejects.toBeInstanceOf(TypeError);
    expect(reload).toHaveBeenCalledOnce();
  });

  it("never reloads without signal", async () => {
    setOnLine(false);
    const reload = vi.fn();
    await expect(loadChunk(missing, reload)).rejects.toBeInstanceOf(TypeError);
    expect(reload).not.toHaveBeenCalled();
  });
});
