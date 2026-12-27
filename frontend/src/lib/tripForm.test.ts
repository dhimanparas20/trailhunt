import { describe, expect, it } from "vitest";

import type { TrekDetail } from "../api/auth";
import { changedFields, EMPTY_DRAFT, toDraft, toPayload } from "./tripForm";

const trek = {
  title: "Kedarkantha",
  description: "",
  location: "",
  state: "",
  meeting_point: "",
  map_location: "",
  start_date: "2030-01-01",
  end_date: "2030-01-05",
  kind: "TRIP",
  trip_type: "Food crawl",
  difficulty: "EASY",
  status: "PLANNING",
  is_listed: true,
  max_participants: 12,
  cost_estimate: "3000.00",
  cost_includes: ["Travel"],
} as unknown as TrekDetail;

describe("the trip form", () => {
  it("sends only what the host changed", () => {
    const draft = toDraft(trek);
    expect(changedFields(toPayload(draft), toPayload(draft))).toEqual({});

    const edited = { ...draft, form: { ...draft.form, title: "Kedarkantha 2" }, costIncludes: ["Travel", "Food", " "] };
    expect(changedFields(toPayload(draft), toPayload(edited))).toEqual({
      title: "Kedarkantha 2",
      cost_includes: ["Travel", "Food"],
    });
  });

  it("clears the dates when they are to be decided", () => {
    const draft = toDraft(trek);
    expect(changedFields(toPayload(draft), toPayload({ ...draft, datesTbd: true }))).toEqual({
      start_date: null,
      end_date: null,
    });
  });

  it("keeps a trip type in the host's own words", () => {
    const { form } = toDraft(trek);
    expect(form).toMatchObject({ trip_type: "Other", custom_type: "Food crawl" });
    expect(toPayload(toDraft(trek)).trip_type).toBe("Food crawl");
    expect(toPayload(EMPTY_DRAFT)).toMatchObject({ trip_type: "" });
    expect(toPayload(EMPTY_DRAFT)).not.toHaveProperty("custom_type");
  });
});
