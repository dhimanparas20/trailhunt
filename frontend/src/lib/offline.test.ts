import { describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client";
import type { ChecklistResponse } from "../api/content";
import { me } from "../test/fakes";
import {
  applyChecklist,
  flushTicks,
  offlineFirst,
  OFFLINE_KEY,
  openOffline,
  pendingTicks,
  queueTick,
  savedMe,
  savedTrips,
  wipeOffline,
  type Tick,
} from "./offline";

const trek = () => Promise.resolve({ title: "Kedarkantha" });
const offline = () => Promise.reject(new TypeError("Failed to fetch"));
const tick = (id: number, value: boolean, kind: Tick["kind"] = "item"): Tick => ({ slug: "kk", kind, id, value });

describe("saved trips", () => {
  it("serves the saved copy when the API cannot be reached", async () => {
    openOffline(me(1));
    await offlineFirst("kk", "trek", trek);

    await expect(offlineFirst("kk", "trek", offline)).resolves.toEqual({ title: "Kedarkantha" });
    await expect(offlineFirst("kk", "trek", () => Promise.reject(new ApiError(503, "down")))).resolves.toBeTruthy();
    expect(savedTrips()).toEqual([{ slug: "kk", title: "Kedarkantha" }]);
  });

  it("never gives one user's copy to another", async () => {
    openOffline(me(1));
    await offlineFirst("kk", "trek", trek);
    queueTick(tick(5, true));

    openOffline(me(2));

    await expect(offlineFirst("kk", "trek", offline)).rejects.toBeInstanceOf(TypeError);
    expect(savedTrips()).toEqual([]);
    expect(pendingTicks()).toEqual([]);
  });

  it("is gone after logout, and late responses do not write it back", async () => {
    openOffline(me(1));
    let finish!: (value: { title: string }) => void;
    const request = offlineFirst("kk", "trek", () => new Promise<{ title: string }>((resolve) => (finish = resolve)));

    wipeOffline();
    finish({ title: "Kedarkantha" });
    await request;

    expect(localStorage.getItem(OFFLINE_KEY)).toBeNull();
  });

  it("drops a trip I was removed from", async () => {
    openOffline(me(1));
    await offlineFirst("kk", "trek", trek);
    const gone = () => Promise.reject(new ApiError(404, "Not found"));

    await expect(offlineFirst("kk", "trek", gone)).rejects.toMatchObject({ status: 404 });
    await expect(offlineFirst("kk", "trek", offline)).rejects.toBeInstanceOf(TypeError);
  });

  it("does not hide a rejected session behind the saved copy", async () => {
    openOffline(me(1));
    await offlineFirst("kk", "trek", trek);
    await expect(offlineFirst("kk", "trek", () => Promise.reject(new ApiError(401, "no")))).rejects.toMatchObject({
      status: 401,
    });
  });

  it("keeps no contact or health details about me", () => {
    openOffline(me(1, "Asha"));
    const stored = localStorage.getItem(OFFLINE_KEY)!;
    expect(savedMe()?.profile.display_name).toBe("Asha");
    for (const secret of ["example.test", "0000000000", "O+", "private"]) expect(stored).not.toContain(secret);
  });
});

describe("queued ticks", () => {
  const checklist = {
    items: [
      { category: "GEAR", packed: 0, total: 2, items: [{ id: 1, checked: false }, { id: 2, checked: false }] },
    ],
    progress: { packed: 0, total: 2 },
    general_items: [{ id: 9, done: false }],
  } as unknown as ChecklistResponse;

  it("keeps the last value per item", () => {
    openOffline(me(1));
    queueTick(tick(1, true));
    queueTick(tick(1, false));
    queueTick(tick(1, true, "shared"));
    expect(pendingTicks()).toEqual([tick(1, false), tick(1, true, "shared")]);
  });

  it("shows them on the checklist with matching counts, however often applied", () => {
    openOffline(me(1));
    queueTick(tick(1, true));
    queueTick(tick(9, true, "shared"));

    const once = applyChecklist("kk", checklist);
    const twice = applyChecklist("kk", once);

    expect(twice.progress).toEqual({ packed: 1, total: 2 });
    expect(twice.items[0]).toMatchObject({ packed: 1 });
    expect(twice.general_items[0].done).toBe(true);
    expect(checklist.progress.packed).toBe(0);
  });

  it("sends in order and empties the queue", async () => {
    openOffline(me(1));
    queueTick(tick(1, true));
    queueTick(tick(2, true));
    const send = vi.fn().mockResolvedValue(null);

    await expect(flushTicks(send)).resolves.toEqual({ sent: 2, refused: 0 });
    expect(send.mock.calls.map(([entry]) => entry.id)).toEqual([1, 2]);
    expect(pendingTicks()).toEqual([]);
  });

  it.each([new TypeError("offline"), new ApiError(500, "x"), new ApiError(429, "x"), new ApiError(401, "x")])(
    "keeps them for later after %s",
    async (error) => {
      openOffline(me(1));
      queueTick(tick(1, true));
      queueTick(tick(2, true));
      const send = vi.fn().mockRejectedValue(error);

      await flushTicks(send);

      expect(send).toHaveBeenCalledOnce();
      expect(pendingTicks()).toHaveLength(2);
    },
  );

  it("drops a tick the API refuses and carries on", async () => {
    openOffline(me(1));
    queueTick(tick(1, true));
    queueTick(tick(2, true));
    const send = vi.fn().mockRejectedValueOnce(new ApiError(404, "deleted")).mockResolvedValue(null);

    await expect(flushTicks(send)).resolves.toEqual({ sent: 1, refused: 1 });
    expect(pendingTicks()).toEqual([]);
  });

  it("keeps a newer value ticked while the old one was being sent", async () => {
    openOffline(me(1));
    queueTick(tick(1, true));
    await flushTicks(async () => queueTick(tick(1, false)));
    expect(pendingTicks()).toEqual([tick(1, false)]);
  });
});
