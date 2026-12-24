/**
 * What a host requires before someone joins: the agreement to share, and only
 * the profile fields that are still empty. Used by the request dialog and by
 * the join-code page; answers are saved to the profile.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import * as api from "../api/auth";
import { fieldError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { EXPERIENCE_LABELS, FITNESS_RATINGS, INDIAN_STATES } from "../lib/format";
import { Button, Input, Select, Textarea } from "./ui";

const MEDICAL = [
  { key: "allergies", label: "Allergies", placeholder: "Food, medicine, dust…" },
  { key: "medications", label: "Medications", placeholder: "Regular medicines you carry" },
  { key: "medical_notes", label: "Medical notes", placeholder: "Asthma, knee issues…" },
];

type Source = { code: string } | { trek: string };

export function useJoinDetails(source: Source, enabled: boolean) {
  const { user, refreshUser } = useAuth();
  const queryClient = useQueryClient();
  const queryKey = ["join-requirements", source];
  const query = useQuery({
    queryKey,
    queryFn: () => api.getJoinRequirements(source),
    enabled: enabled && Boolean(user),
    retry: false,
    // A background refetch must not reshuffle a half-filled form.
    refetchOnWindowFocus: false,
  });
  const [values, setValues] = useState<Record<string, string>>({});
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const [error, setError] = useState<unknown>(null);

  const missing = query.data?.missing ?? [];
  const allRatings = {
    ...Object.fromEntries(FITNESS_RATINGS.map(({ key }) => [key, 5])),
    ...user?.profile.fitness_ratings,
    ...ratings,
  };
  // Trips that require nothing never wait for this check.
  const ready =
    !enabled ||
    (query.isSuccess && missing.every((field) => field === "fitness_ratings" || Boolean(values[field]?.trim())));

  /** Store the answers on the profile, then the server sees nothing missing. */
  const save = async () => {
    setError(null);
    if (missing.length === 0) return;
    const profile: Record<string, unknown> = {};
    const patch: Record<string, unknown> = {};
    for (const field of missing) {
      if (field === "first_name") {
        patch.first_name = values.first_name.trim();
        if (values.last_name?.trim()) patch.last_name = values.last_name.trim();
      } else if (field === "fitness_ratings") profile.fitness_ratings = allRatings;
      else profile[field] = values[field].trim();
    }
    if (Object.keys(profile).length > 0) patch.profile = profile;
    try {
      await api.updateMe(patch);
    } catch (err) {
      setError(err);
      throw err;
    }
    await Promise.all([refreshUser(), queryClient.invalidateQueries({ queryKey })]);
  };

  return {
    requirements: query.data,
    failed: query.error,
    refetch: query.refetch,
    missing,
    ready,
    save,
    fields: { missing, values, setValues, ratings: allRatings, setRatings, error },
  };
}

export function JoinDetailsFields({
  missing,
  values,
  setValues,
  ratings,
  setRatings,
  error,
}: ReturnType<typeof useJoinDetails>["fields"]) {
  if (missing.length === 0) return null;
  const has = (field: string) => missing.includes(field);
  const bind = (field: string) => ({
    value: values[field] ?? "",
    onChange: (event: { target: { value: string } }) => {
      const { value } = event.target;
      setValues((current) => ({ ...current, [field]: value }));
    },
  });
  const medical = MEDICAL.filter(({ key }) => has(key));

  return (
    <div className="mt-4 flex flex-col gap-4">
      <div>
        <p className="text-sm font-bold text-ink">Fill in what's missing</p>
        <p className="mt-0.5 text-xs text-muted">Saved to your profile, so you only do this once.</p>
      </div>

      {has("first_name") ? (
        <div className="grid grid-cols-2 items-end gap-3">
          <Input label="First name" autoComplete="given-name" maxLength={150} error={fieldError(error, "first_name")} {...bind("first_name")} />
          <Input label="Last name" placeholder="Optional" autoComplete="family-name" maxLength={150} {...bind("last_name")} />
        </div>
      ) : null}
      {has("gender") ? (
        <Select label="Gender" {...bind("gender")}>
          <option value="">Choose</option>
          <option value="FEMALE">Female</option>
          <option value="MALE">Male</option>
          <option value="OTHER">Other</option>
        </Select>
      ) : null}
      {has("date_of_birth") ? (
        <Input
          label="Date of birth"
          type="date"
          max={new Date().toISOString().slice(0, 10)}
          hint="The host sees your age, not the date."
          error={fieldError(error, "date_of_birth")}
          {...bind("date_of_birth")}
        />
      ) : null}
      {has("city") ? <Input label="City" placeholder="Dehradun" maxLength={80} {...bind("city")} /> : null}
      {has("state") ? (
        <Select label="State / UT" {...bind("state")}>
          <option value="">Choose</option>
          {INDIAN_STATES.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </Select>
      ) : null}

      {has("trekking_experience") ? (
        <Select label="Travel experience" {...bind("trekking_experience")}>
          <option value="">Choose</option>
          {Object.entries(EXPERIENCE_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      ) : null}
      {has("fitness_ratings") ? (
        <div>
          <p className="mb-1.5 text-[13px] font-semibold text-ink-2">Rate your fitness (1-10)</p>
          <div className="well rounded-2xl px-4 py-1">
            {FITNESS_RATINGS.map(({ key, label }) => (
              <label key={key} className="flex min-h-11 items-center gap-3 text-sm text-ink-2">
                <span className="w-24 shrink-0">{label}</span>
                <input
                  type="range"
                  min="1"
                  max="10"
                  value={ratings[key]}
                  onChange={(event) => {
                    const score = Number(event.target.value);
                    setRatings((current) => ({ ...current, [key]: score }));
                  }}
                  className="min-w-0 flex-1 accent-accent"
                />
                <span className="tabular w-6 text-right font-bold text-accent">{ratings[key]}</span>
              </label>
            ))}
          </div>
        </div>
      ) : null}
      {medical.map(({ key, label, placeholder }) =>
        key === "medical_notes" ? (
          <Textarea key={key} label={label} rows={2} placeholder={placeholder} {...bind(key)} />
        ) : (
          <Input key={key} label={label} placeholder={placeholder} {...bind(key)} />
        ),
      )}
      {medical.some(({ key }) => !values[key]?.trim()) ? (
        <Button
          type="button"
          className="self-start"
          onClick={() =>
            setValues((current) => ({
              ...current,
              ...Object.fromEntries(medical.filter(({ key }) => !current[key]?.trim()).map(({ key }) => [key, "None"])),
            }))
          }
        >
          Nothing to declare
        </Button>
      ) : null}
      {has("emergency_contact") ? (
        <Input
          label="Emergency contact"
          placeholder="Name and phone number"
          hint="Someone the host can call if things go wrong."
          {...bind("emergency_contact")}
        />
      ) : null}
    </div>
  );
}

/** Agreement to share the personal details a host requires. */
export function PersonalConsent({ checked, onChange }: { checked: boolean; onChange: (agreed: boolean) => void }) {
  return (
    <ConsentBox checked={checked} onChange={onChange} required label="Share my gender and personal details with the host">
      This host requires it. They see your name, gender, age, city and state.
    </ConsentBox>
  );
}

/** Agreement to share the safety profile: required by some hosts, optional otherwise. */
export function SafetyConsent({
  checked,
  onChange,
  required,
}: {
  checked: boolean;
  onChange: (agreed: boolean) => void;
  required: boolean;
}) {
  return (
    <ConsentBox checked={checked} onChange={onChange} required={required} label="Share my safety details with the host">
      {required
        ? "This host requires it. "
        : "Optional and off by default. "}
      They see your experience, fitness ratings, medical details, phone and emergency contact.
    </ConsentBox>
  );
}

function ConsentBox({
  checked,
  onChange,
  required,
  label,
  children,
}: {
  checked: boolean;
  onChange: (agreed: boolean) => void;
  required: boolean;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label
      className={`mt-3 flex cursor-pointer items-start gap-3 rounded-xl border p-3 text-left ${
        required && !checked ? "border-warn/40 bg-warn/10" : "border-line bg-glass-2"
      }`}
    >
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 size-4 shrink-0 accent-accent"
      />
      <span className="text-sm text-ink-2">
        {label}
        {required ? (
          <span className="ml-1.5 rounded-full bg-warn/20 px-2 py-0.5 text-[11px] font-bold tracking-wide text-warn uppercase">
            Required
          </span>
        ) : null}
        <span className="mt-0.5 block text-xs text-muted">{children}</span>
      </span>
    </label>
  );
}
