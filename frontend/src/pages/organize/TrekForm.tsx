/** Create or edit a trip (organizer form): trek vs trip kinds, cover image
 * with live preview, cost includes editor, ₹-only cost. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Suspense, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Image as ImageIcon, Mountains, Plus, X } from "@phosphor-icons/react";

import * as api from "../../api/auth";
import { useToast } from "../../components/Toast";
import { ApiError } from "../../api/client";
import { TRIP_TYPES, INDIAN_STATES } from "../../lib/format";
import { Button, EmptyState, GlassCard, Input, LoadError, Select, Skeleton, Textarea } from "../../components/ui";
import { useObjectUrl } from "../../lib/objectUrl";
import { changedFields, EMPTY_DRAFT, toDraft, toPayload, type Draft, type TripFields as Form } from "../../lib/tripForm";
import { lazyNamed } from "../../lib/lazy";

const MapLocationPicker = lazyNamed(() => import("../../components/MapLocationPicker"), "MapLocationPicker");

export function TrekForm() {
  const { slug } = useParams<{ slug?: string }>();
  const isEdit = Boolean(slug);
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();

  // Its own fetch, always fresh: filling the form from a remembered copy would
  // save old values over what a co-host changed since.
  const existing = useQuery({
    queryKey: ["trek-edit", slug],
    queryFn: () => api.getTrek(slug!),
    enabled: isEdit,
    gcTime: 0,
    staleTime: Infinity,
  });

  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [original, setOriginal] = useState<Draft | null>(null);
  const [coverImage, setCoverImage] = useState<File | null>(null);
  const coverPreview = useObjectUrl(coverImage);

  if (existing.data && !original) {
    const loaded = toDraft(existing.data);
    setDraft(loaded);
    setOriginal(loaded);
  }

  const { form, costIncludes, datesTbd } = draft;
  const setForm = (change: (current: Form) => Form) => setDraft((current) => ({ ...current, form: change(current.form) }));
  const setCostIncludes = (change: (current: string[]) => string[]) =>
    setDraft((current) => ({ ...current, costIncludes: change(current.costIncludes) }));

  const save = useMutation({
    mutationFn: async () => {
      const payload = toPayload(draft);
      if (!slug || !original) return api.createTrek(payload as unknown as api.TrekWrite, coverImage);
      const patch = changedFields(toPayload(original), payload);
      if (!coverImage && Object.keys(patch).length === 0) return existing.data!;
      return api.updateTrek(slug, patch as Partial<api.TrekWrite>, coverImage);
    },
    onSuccess: (trek) => {
      toast.success(isEdit ? "Trip updated." : "Trip created.");
      void queryClient.invalidateQueries({ queryKey: ["trek", trek.slug] });
      void queryClient.invalidateQueries({ queryKey: ["public-trek", trek.slug] });
      void queryClient.invalidateQueries({ queryKey: ["organized-treks"] });
      navigate(`/organize/${trek.slug}`, { replace: true });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save the trip."),
  });

  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  if (isEdit && !original) {
    if (!existing.isError) {
      return (
        <div className="mx-auto flex w-full max-w-2xl flex-col gap-4">
          <Skeleton className="h-16" />
          <Skeleton className="h-96" />
        </div>
      );
    }
    return existing.error instanceof ApiError && [403, 404].includes(existing.error.status) ? (
      <EmptyState title="Trip not found" note="It doesn't exist, or you're not one of its hosts." />
    ) : (
      <LoadError title="Couldn't load this trip" busy={existing.isFetching} onRetry={() => void existing.refetch()} />
    );
  }

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6">
      <header>
        <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] sm:text-4xl text-ink">
          {isEdit ? "Edit trip" : "Start a trip"}
        </h1>
        <p className="mt-1 text-sm text-ink-2">
          {isEdit ? "Update the plan — members see changes immediately." : "You'll be the host. Everything else (checklists, links, expenses) comes after."}
        </p>
      </header>

      <GlassCard className="flex flex-col gap-4">
        {/* Cover image on top, with live preview */}
        <div>
          <p className="mb-1.5 text-[12.5px] font-semibold text-ink-2">Cover image (optional, max 5 MB)</p>
          <label className="press block cursor-pointer">
            {coverPreview || existing.data?.cover_image_url ? (
              <span className="relative block overflow-hidden rounded-2xl border border-line">
                <img
                  src={coverPreview ?? existing.data?.cover_image_url ?? ""}
                  alt="Cover preview"
                  className="h-40 w-full object-cover sm:h-52"
                />
                {coverPreview ? (
                  <span className="absolute top-2 right-2 rounded-full bg-black/60 px-3 py-1 text-[11px] font-semibold text-white">
                    New image · tap to change
                  </span>
                ) : null}
              </span>
            ) : (
              <span className="flex h-28 flex-col items-center justify-center gap-1.5 rounded-2xl border border-dashed border-line bg-glass-2 text-muted">
                <ImageIcon size={22} />
                <span className="text-[13px] font-semibold">Tap to upload a cover photo</span>
              </span>
            )}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0] ?? null;
                if (file && file.size > 5 * 1024 * 1024) {
                  toast.error("Cover image must be under 5 MB.");
                  return;
                }
                setCoverImage(file);
              }}
            />
          </label>
        </div>

        <Input
          label="Trip title"
          required
          placeholder="Kedarkantha Winter Summit · Goa Weekend · Jaipur Walk"
          value={form.title}
          onChange={set("title")}
        />
        <Textarea
          label="Description"
          rows={4}
          placeholder="What makes this trip special? Terrain, expectations, what to be ready for…"
          value={form.description}
          onChange={set("description")}
        />

        {/* Kind: trek vs trip — drives difficulty/trip-type below */}
        <div className="grid gap-4 sm:grid-cols-2">
          <Select label="Type" value={form.kind} onChange={set("kind")}>
            <option value="TRIP">Trip (general)</option>
            <option value="TREK">Trek (mountain trail)</option>
          </Select>
          {form.kind === "TREK" ? (
            <Select label="Difficulty" value={form.difficulty} onChange={set("difficulty")}>
              <option value="EASY">Easy</option>
              <option value="MODERATE">Moderate</option>
              <option value="HARD">Hard</option>
              <option value="EXTREME">Extreme</option>
            </Select>
          ) : (
            <Select label="Trip type" value={form.trip_type} onChange={set("trip_type")}>
              <option value="">Pick one (optional)</option>
              {TRIP_TYPES.map((entry) => (
                <option key={entry.value} value={entry.value}>
                  {entry.label}
                </option>
              ))}
            </Select>
          )}
          {form.kind === "TRIP" && form.trip_type === "Other" ? (
            <div className="sm:col-span-2">
              <Input
                label="Describe the trip type"
                placeholder="Photography tour, food crawl…"
                maxLength={60}
                value={form.custom_type}
                onChange={set("custom_type")}
              />
            </div>
          ) : null}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Input label="Location / region" placeholder="Uttarkashi, Uttarakhand" value={form.location} onChange={set("location")} />
          <Select label="State / UT" value={form.state} onChange={set("state")}>
            <option value="">Not set</option>
            {INDIAN_STATES.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </Select>
          <Input label="Meeting point" placeholder="Dehradun station, 6 AM" value={form.meeting_point} onChange={set("meeting_point")} />
          <Select label="Status" value={form.status} onChange={set("status")}>
            <option value="PLANNING">Planning</option>
            <option value="CONFIRMED">Confirmed</option>
            <option value="ONGOING">Ongoing</option>
            <option value="COMPLETED">Completed</option>
            <option value="CANCELLED">Cancelled</option>
          </Select>
          <Input label="Start date" type="date" value={datesTbd ? "" : form.start_date} onChange={set("start_date")} disabled={datesTbd} className={datesTbd ? "opacity-50" : ""} />
          <Input label="End date" type="date" value={datesTbd ? "" : form.end_date} onChange={set("end_date")} disabled={datesTbd} className={datesTbd ? "opacity-50" : ""} />
          <label className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3 sm:col-span-2">
            <input
              type="checkbox"
              checked={datesTbd}
              onChange={(event) => setDraft((current) => ({ ...current, datesTbd: event.target.checked }))}
              className="size-4 accent-accent"
            />
            <span className="flex-1 text-sm text-ink-2">
              Dates to be decided (TBD)
              <span className="block text-xs text-muted">Publish without dates and add them later by editing the trip.</span>
            </span>
          </label>
          <Input label="Max participants" type="number" min="1" placeholder="No limit" value={form.max_participants} onChange={set("max_participants")} />
          <Input
            label="Estimated cost (per person, ₹)"
            type="number"
            min="0"
            step="0.01"
            placeholder="7500"
            value={form.cost_estimate}
            onChange={set("cost_estimate")}
            hint="Shown as ₹ on the trip page — Indian platform, rupees only."
          />
        </div>

        {/* Destination pin on a real map (search + click-to-pin) */}
        <Suspense fallback={<div className="th-shimmer h-64 rounded-3xl bg-glass-3" />}>
          <MapLocationPicker value={form.map_location} onChange={(next) => setForm((current) => ({ ...current, map_location: next }))} />
        </Suspense>

        {/* Cost includes editor */}
        <div>
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <p className="text-[12.5px] font-semibold text-ink-2">What does this cost include? (optional)</p>
            <button
              type="button"
              onClick={() => setCostIncludes((current) => [...current, ""])}
              className="press flex items-center gap-1 rounded-full border border-line bg-glass-2 px-3 py-1 text-[12px] font-semibold text-ink-2 hover:text-ink"
            >
              <Plus size={13} /> Add item
            </button>
          </div>
          {costIncludes.length === 0 ? (
            <p className="text-xs text-muted">e.g. travel, stay, food — guests love a transparent breakdown.</p>
          ) : (
            <div className="flex flex-col gap-2">
              {costIncludes.map((entry, index) => (
                <div key={index} className="flex items-center gap-2">
                  <Input
                    label=""
                    aria-label={`Cost includes ${index + 1}`}
                    placeholder="Travel from Dehradun"
                    value={entry}
                    onChange={(event) =>
                      setCostIncludes((current) =>
                        current.map((item, i) => (i === index ? event.target.value : item)),
                      )
                    }
                    className="flex-1"
                  />
                  <button
                    type="button"
                    aria-label={`Remove item ${index + 1}`}
                    onClick={() => setCostIncludes((current) => current.filter((_, i) => i !== index))}
                    className="press shrink-0 rounded-lg p-2 text-muted hover:text-danger"
                  >
                    <X size={15} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <label className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
          <input
            type="checkbox"
            checked={form.is_listed}
            onChange={(event) => setForm((current) => ({ ...current, is_listed: event.target.checked }))}
            className="size-4 accent-accent"
          />
          <span className="flex-1 text-sm text-ink-2">
            List publicly
            <span className="block text-xs text-muted">
              Listed trips appear in Browse and anyone can request to join. Unlisted trips are join-link only.
            </span>
          </span>
        </label>

        {form.is_listed ? (
          <label className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
            <input
              type="checkbox"
              checked={form.auto_accept}
              onChange={(event) => setForm((current) => ({ ...current, auto_accept: event.target.checked }))}
              className="size-4 accent-accent"
            />
            <span className="flex-1 text-sm text-ink-2">
              Auto-accept join requests
              <span className="block text-xs text-muted">
                On: public join requests are approved instantly, no review needed. Off (default): you review
                each request. Invite links work the same either way.
              </span>
            </span>
          </label>
        ) : null}

        <label className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
          <input
            type="checkbox"
            checked={form.require_health_info}
            onChange={(event) => setForm((current) => ({ ...current, require_health_info: event.target.checked }))}
            className="size-4 accent-accent"
          />
          <span className="flex-1 text-sm text-ink-2">
            Require safety details
            <span className="block text-xs text-muted">
              People must fill in and share their experience, fitness ratings, medical details and emergency
              contact before they join. Off: sharing is optional.
            </span>
          </span>
        </label>

        <label className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
          <input
            type="checkbox"
            checked={form.require_personal_info}
            onChange={(event) => setForm((current) => ({ ...current, require_personal_info: event.target.checked }))}
            className="size-4 accent-accent"
          />
          <span className="flex-1 text-sm text-ink-2">
            Require gender and personal details
            <span className="block text-xs text-muted">
              People must fill in and share their name, gender, date of birth, city and state before they join.
            </span>
          </span>
        </label>
        <Select
          label="Who can join"
          value={form.gender_policy}
          onChange={(event) => setForm((current) => ({ ...current, gender_policy: event.target.value }))}
        >
          <option value="ANY">Everyone</option>
          <option value="FEMALE">Women only</option>
          <option value="MALE">Men only</option>
        </Select>
        {form.gender_policy !== "ANY" ? (
          <p className="px-1 text-xs text-muted">
            Checked against the gender on each person's profile, for public requests and invite links alike.
          </p>
        ) : null}
        {form.require_health_info || form.require_personal_info || form.gender_policy !== "ANY" ? (
          <p className="px-1 text-xs text-muted">
            Applies to join requests and invite links. People already on the trip aren't affected.
          </p>
        ) : null}

        <div className="flex justify-end gap-2">
          <Button onClick={() => navigate(-1)}>Cancel</Button>
          <Button variant="primary" busy={save.isPending} disabled={form.title.trim().length < 3} onClick={() => save.mutate()}>
            <Mountains size={16} weight="fill" /> {isEdit ? "Save changes" : "Create trip"}
          </Button>
        </div>
      </GlassCard>
    </div>
  );
}
