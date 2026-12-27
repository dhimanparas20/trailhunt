/** Turns a trip into the edit form's values and back into what the API takes. */

import type { TrekDetail } from "../api/auth";
import { TRIP_TYPES } from "./format";

export const EMPTY_FIELDS = {
  title: "",
  description: "",
  location: "",
  state: "",
  meeting_point: "",
  map_location: "",
  start_date: "",
  end_date: "",
  kind: "TRIP" as "TRIP" | "TREK",
  /** One of TRIP_TYPES, or "" when not picked. */
  trip_type: "",
  /** The host's own words, used when trip_type is "Other". */
  custom_type: "",
  difficulty: "EASY",
  status: "PLANNING",
  is_listed: true,
  auto_accept: false,
  require_health_info: false,
  require_personal_info: false,
  gender_policy: "ANY",
  max_participants: "",
  cost_estimate: "",
};

export type TripFields = typeof EMPTY_FIELDS;

export interface Draft {
  form: TripFields;
  costIncludes: string[];
  datesTbd: boolean;
}

export const EMPTY_DRAFT: Draft = { form: EMPTY_FIELDS, costIncludes: [], datesTbd: false };

export function toDraft(trek: TrekDetail): Draft {
  const known = !trek.trip_type || TRIP_TYPES.some((entry) => entry.value === trek.trip_type);
  return {
    form: {
      title: trek.title,
      description: trek.description,
      location: trek.location,
      state: trek.state ?? "",
      meeting_point: trek.meeting_point,
      map_location: trek.map_location ?? "",
      start_date: trek.start_date ?? "",
      end_date: trek.end_date ?? "",
      kind: trek.kind,
      trip_type: known ? trek.trip_type : "Other",
      custom_type: known ? "" : trek.trip_type,
      difficulty: trek.difficulty,
      status: trek.status,
      is_listed: trek.is_listed,
      auto_accept: trek.auto_accept ?? false,
      require_health_info: trek.require_health_info ?? false,
      require_personal_info: trek.require_personal_info ?? false,
      gender_policy: trek.gender_policy ?? "ANY",
      max_participants: trek.max_participants ? String(trek.max_participants) : "",
      cost_estimate: trek.cost_estimate ?? "",
    },
    costIncludes: trek.cost_includes ?? [],
    datesTbd: !trek.start_date && !trek.end_date,
  };
}

export function toPayload({ form, costIncludes, datesTbd }: Draft): Record<string, unknown> {
  const { custom_type, ...fields } = form;
  const type = form.trip_type === "Other" ? custom_type.trim() || "Other" : form.trip_type;
  return {
    ...fields,
    title: form.title.trim(),
    description: form.description.trim(),
    location: form.location.trim(),
    meeting_point: form.meeting_point.trim(),
    start_date: datesTbd ? null : form.start_date || null,
    end_date: datesTbd ? null : form.end_date || null,
    trip_type: form.kind === "TRIP" ? type : "",
    max_participants: form.max_participants ? Number(form.max_participants) : null,
    cost_estimate: form.cost_estimate || null,
    cost_includes: costIncludes.map((item) => item.trim()).filter(Boolean),
  };
}

/** Only what the host changed, so a co-host's edit to another field survives. */
export function changedFields(before: Record<string, unknown>, after: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(after).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(before[key])),
  );
}
