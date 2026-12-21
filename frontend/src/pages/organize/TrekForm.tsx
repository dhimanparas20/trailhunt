/** Create or edit a trip (organizer form). */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Mountains } from "@phosphor-icons/react";

import * as api from "../../api/auth";
import { useToast } from "../../components/Toast";
import { ApiError } from "../../api/client";
import { Button, GlassCard, Input, Select, Textarea } from "../../components/ui";

const EMPTY = {
  title: "",
  description: "",
  location: "",
  state: "",
  meeting_point: "",
  start_date: "",
  end_date: "",
  difficulty: "EASY",
  status: "PLANNING",
  is_listed: true,
  max_participants: "",
  cost_estimate: "",
  currency: "INR",
};

export function TrekForm() {
  const { slug } = useParams<{ slug?: string }>();
  const isEdit = Boolean(slug);
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();

  const existing = useQuery({
    queryKey: ["trek", slug],
    queryFn: () => api.getTrek(slug!),
    enabled: isEdit,
  });

  const [form, setForm] = useState(EMPTY);
  const [coverImage, setCoverImage] = useState<File | null>(null);
  const [hydrated, setHydrated] = useState(false);

  if (isEdit && existing.data && !hydrated) {
    const trek = existing.data;
    setForm({
      title: trek.title,
      description: trek.description,
      location: trek.location,
      state: trek.state ?? "",
      meeting_point: trek.meeting_point,
      start_date: trek.start_date ?? "",
      end_date: trek.end_date ?? "",
      difficulty: trek.difficulty,
      status: trek.status,
      is_listed: trek.is_listed,
      max_participants: "",
      cost_estimate: trek.cost_estimate ?? "",
      currency: trek.currency,
    });
    setHydrated(true);
  }

  const save = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = {
        title: form.title.trim(),
        description: form.description.trim(),
        location: form.location.trim(),
        state: form.state,
        meeting_point: form.meeting_point.trim(),
        start_date: form.start_date || null,
        end_date: form.end_date || null,
        difficulty: form.difficulty,
        status: form.status,
        is_listed: form.is_listed,
        cost_estimate: form.cost_estimate ? form.cost_estimate : null,
        currency: form.currency,
      };
      if (form.max_participants) payload.max_participants = Number(form.max_participants);
      else if (isEdit) payload.max_participants = null;
      if (!isEdit) return api.createTrek(payload as unknown as api.TrekWrite, coverImage);
      return api.updateTrek(slug!, payload as Partial<api.TrekWrite>, coverImage ?? undefined);
    },
    onSuccess: (trek) => {
      toast.success(isEdit ? "Trip updated." : "Trip created.");
      void queryClient.invalidateQueries({ queryKey: ["trek", trek.slug] });
      void queryClient.invalidateQueries({ queryKey: ["organized-treks"] });
      navigate(`/organize/${trek.slug}`, { replace: true });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save the trip."),
  });

  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight text-ink">
          {isEdit ? "Edit trip" : "Start a trip"}
        </h1>
        <p className="mt-1 text-sm text-ink-2">
          {isEdit ? "Update the plan — members see changes immediately." : "You'll be the organizer. Everything else (checklists, links, expenses) comes after."}
        </p>
      </header>

      <GlassCard className="flex flex-col gap-4">
        <Input
          label="Trip title"
          required
          placeholder="Kedarkantha Winter Summit"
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
        <div className="grid gap-4 sm:grid-cols-2">
          <Input label="Location / region" placeholder="Uttarkashi, Uttarakhand" value={form.location} onChange={set("location")} />
          <Select label="State / UT" value={form.state} onChange={set("state")}>
            <option value="">Not set</option>
            {[
              "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
              "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
              "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab",
              "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
              "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
              "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
              "Lakshadweep", "Puducherry",
            ].map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </Select>
          <Input label="Meeting point" placeholder="Dehradun station, 6 AM" value={form.meeting_point} onChange={set("meeting_point")} />
          <Input label="Start date" type="date" value={form.start_date} onChange={set("start_date")} />
          <Input label="End date" type="date" value={form.end_date} onChange={set("end_date")} />
          <Select label="Difficulty" value={form.difficulty} onChange={set("difficulty")}>
            <option value="EASY">Easy</option>
            <option value="MODERATE">Moderate</option>
            <option value="HARD">Hard</option>
            <option value="EXTREME">Extreme</option>
          </Select>
          <Select label="Status" value={form.status} onChange={set("status")}>
            <option value="PLANNING">Planning</option>
            <option value="CONFIRMED">Confirmed</option>
            <option value="ONGOING">Ongoing</option>
            <option value="COMPLETED">Completed</option>
            <option value="CANCELLED">Cancelled</option>
          </Select>
          <Input label="Max participants" type="number" min="1" placeholder="No limit" value={form.max_participants} onChange={set("max_participants")} />
          <Input label="Estimated cost" type="number" min="0" step="0.01" placeholder="7500" value={form.cost_estimate} onChange={set("cost_estimate")} />
          <Select label="Currency" value={form.currency} onChange={set("currency")}>
            <option value="INR">INR ₹</option>
            <option value="USD">USD $</option>
            <option value="EUR">EUR €</option>
            <option value="NPR">NPR ₨</option>
          </Select>
          <label className="flex items-center gap-3 rounded-xl border border-line bg-glass-2 px-4 py-3">
            <span className="flex-1 text-sm text-ink-2">Cover image (optional, max 5 MB)</span>
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0] ?? null;
                if (file && file.size > 5 * 1024 * 1024) {
                  alert("Cover image must be under 5 MB.");
                  return;
                }
                setCoverImage(file);
              }}
            />
            <span className="text-xs font-semibold text-accent">{coverImage?.name ?? "Choose"}</span>
          </label>
        </div>

        <label className="flex items-center gap-3 rounded-xl border border-line bg-glass-2 px-4 py-3">
          <input
            type="checkbox"
            checked={form.is_listed}
            onChange={(event) => setForm((current) => ({ ...current, is_listed: event.target.checked }))}
            className="size-4 accent-[#2dd4bf]"
          />
          <span className="flex-1 text-sm text-ink-2">
            List publicly
            <span className="block text-xs text-muted">
              Listed trips appear in Browse and anyone can request to join. Unlisted trips are join-link only.
            </span>
          </span>
        </label>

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
