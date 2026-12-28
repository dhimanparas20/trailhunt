import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { pausedText } from "../components/SiteNotice";
import { adminApi, adminToken, setSignedOutHandler, signIn, toCsv } from "./client";
import { toForm, toSend, type Field } from "./Records";

const answer = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const fetcher = vi.fn();

beforeEach(() => {
  localStorage.clear();
  fetcher.mockReset();
  vi.stubGlobal("fetch", fetcher);
});
afterEach(() => vi.unstubAllGlobals());

describe("admin client", () => {
  it("keeps its token apart from the site's and sends it with its own scheme", async () => {
    localStorage.setItem("trailhunt_access", "site-token");
    fetcher.mockResolvedValueOnce(answer(200, { token: "panel-token" }));
    await signIn("a@example.com", "x");
    fetcher.mockResolvedValueOnce(answer(200, {}));
    await adminApi("me/");
    expect(fetcher.mock.calls[0][1].headers.Authorization).toBeUndefined();
    expect(fetcher.mock.calls[1][1].headers.Authorization).toBe("Panel panel-token");
    expect(localStorage.getItem("trailhunt_access")).toBe("site-token");
    expect(localStorage.getItem("trailhunt_no_count")).toBe("1");
  });

  it("signs out when the session has ended, but not on a wrong password", async () => {
    const ended = vi.fn();
    setSignedOutHandler(ended);
    fetcher.mockResolvedValueOnce(answer(403, { message: "Wrong email or password" }));
    await expect(signIn("a@example.com", "x")).rejects.toThrow("Wrong email or password");
    expect(ended).not.toHaveBeenCalled();
    adminToken.set("old");
    fetcher.mockResolvedValueOnce(answer(401, { message: "ended" }));
    await expect(adminApi("me/")).rejects.toThrow("ended");
    expect(ended).toHaveBeenCalledOnce();
    expect(adminToken.get()).toBeNull();
  });
});

describe("toCsv", () => {
  it("quotes cells and disarms formulas", () => {
    const csv = toCsv(["Name", "Count"], [['=HYPERLINK("x")', 3], ["a,b", -1], [null, undefined]]);
    expect(csv).toBe('\uFEFF"Name","Count"\r\n"\'=HYPERLINK(""x"")","3"\r\n"a,b","-1"\r\n"",""');
  });
});

describe("pausedText", () => {
  const none = { signups: false, trips: false, joins: false, message: "" };
  it("says what is paused", () => {
    expect(pausedText(none)).toBe("");
    expect(pausedText({ ...none, joins: true })).toBe("Joining trips is paused for now.");
    expect(pausedText({ ...none, signups: true, trips: true, message: "Back at 6." })).toBe("New accounts and new trips are paused for now. Back at 6.");
  });
});

describe("record form", () => {
  const field = (name: string, type: Field["type"], more: Partial<Field> = {}): Field => ({ name, type, label: name, required: false, empty: true, help: "", max: null, default: null, choices: null, ...more });
  const fields = [field("title", "text"), field("listed", "bool", { default: true }), field("start", "date"), field("includes", "lines"), field("trek", "trip"), field("ends", "datetime"), field("km", "decimal")];

  it("starts from the defaults and leaves out what was not filled in", () => {
    const form = toForm(fields, {});
    expect(form).toEqual({ title: "", listed: true, start: "", includes: "", trek: null, ends: "", km: "" });
    expect(toSend(fields, { ...form, title: "Hike", trek: 4 }, null)).toEqual({ title: "Hike", listed: true, trek: 4 });
  });

  it("sends only what changed, and can empty a field", () => {
    const before = toForm(fields, { title: "Hike", listed: false, start: "2027-01-02", includes: ["Tents", "Food"], ends: "2027-01-02T10:00:00Z", km: "7.5" });
    expect(toSend(fields, before, before)).toEqual({});
    expect(toSend(fields, { ...before, title: "", start: "", includes: "Tents\n\n Guide ", km: "" }, before)).toEqual({ title: "", start: null, includes: ["Tents", "Guide"], km: null });
    expect(toSend(fields, { ...before, ends: before.ends + "" }, { ...before, ends: "" })).toEqual({ ends: "2027-01-02T10:00:00.000Z" });
  });
});
