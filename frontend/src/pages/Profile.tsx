/** Profile: identity, avatar, bio, location, fitness, safety, links, theme — tabbed. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  BellRinging,
  Desktop,
  FirstAid,
  Heartbeat,
  IdentificationCard,
  LinkSimple,
  MoonStars,
  Phone,
  Sun,
  Star,
  TrashSimple,
  UserCircle,
} from "@phosphor-icons/react";

import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import * as api from "../api/auth";
import * as hostApi from "../api/host";
import { ApiError, fieldError } from "../api/client";
import { ColorRing, HueChips } from "../components/ColorRing";
import { LINK_META } from "../components/SocialLinks";
import { NotificationsCard } from "../components/NotificationsCard";
import {
  ACCENT_PRESET_HUES,
  BG_PRESET_HUES,
  applyTheme,
  getStoredAccentHue,
  getStoredBgHue,
  getStoredTheme,
  setAccentHue,
  setBgHue,
  type ThemeChoice,
} from "../lib/theme";
import { Badge, Button, GlassCard, Input, SectionTitle, Select, Textarea, Avatar } from "../components/ui";

const EXPERIENCE_OPTIONS = [
  { value: "", label: "Not set" },
  { value: "FIRST_TIMER", label: "First-timer" },
  { value: "BEGINNER", label: "Beginner (< 5 trips)" },
  { value: "INTERMEDIATE", label: "Intermediate (5-15 trips)" },
  { value: "ADVANCED", label: "Advanced (15+ trips)" },
  { value: "EXPERT", label: "Expert / guide-level" },
];

const RATINGS = [
  { key: "strength", label: "Strength" },
  { key: "endurance", label: "Endurance" },
  { key: "altitude", label: "Altitude tolerance" },
] as const;

const INDIAN_STATES = [
  "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
  "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
  "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab",
  "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
  "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
  "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
  "Lakshadweep", "Puducherry",
];

/** The five sites with a field of their own; everything else is an "other link". */
const SOCIALS: { kind: hostApi.HostLinkKind; placeholder: string }[] = [
  { kind: "INSTAGRAM", placeholder: "@yourname" },
  { kind: "YOUTUBE", placeholder: "@yourchannel" },
  { kind: "LINKEDIN", placeholder: "yourname or profile link" },
  { kind: "FACEBOOK", placeholder: "yourname or profile link" },
  { kind: "TIKTOK", placeholder: "@yourname" },
];
const OTHER_KINDS: hostApi.HostLinkKind[] = ["WEBSITE", "X", "WHATSAPP", "EMAIL", "PHONE", "OTHER"];

const TABS = [
  { key: "identity", label: "Identity", icon: <UserCircle size={16} /> },
  { key: "fitness", label: "Fitness & Safety", icon: <Heartbeat size={16} /> },
  { key: "links", label: "Links", icon: <LinkSimple size={16} /> },
  { key: "notifications", label: "Notifications", icon: <BellRinging size={16} /> },
  { key: "settings", label: "Appearance", icon: <Desktop size={16} /> },
] as const;

type TabKey = (typeof TABS)[number]["key"];

export function Profile() {
  const { user, refreshUser } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = (searchParams.get("tab") ?? "identity") as TabKey;

  // Links from elsewhere can open a tab that sits off-screen on phones.
  const railRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const rail = railRef.current;
    const active = rail?.querySelector<HTMLElement>('[aria-current="page"]');
    if (rail && active) rail.scrollLeft = active.offsetLeft - (rail.clientWidth - active.offsetWidth) / 2;
  }, [tab]);

  const [form, setForm] = useState({
    first_name: user?.first_name ?? "",
    last_name: user?.last_name ?? "",
    display_name: user?.profile.display_name ?? "",
    bio: user?.profile.bio ?? "",
    city: user?.profile.city ?? "",
    state: user?.profile.state ?? "",
    gender: user?.profile.gender ?? "",
    date_of_birth: user?.profile.date_of_birth ?? "",
    height_cm: user?.profile.height_cm?.toString() ?? "",
    weight_kg: user?.profile.weight_kg?.toString() ?? "",
    trekking_experience: user?.profile.trekking_experience ?? "",
    allergies: user?.profile.allergies ?? "",
    medications: user?.profile.medications ?? "",
    medical_notes: user?.profile.medical_notes ?? "",
    phone: user?.profile.phone ?? "",
    emergency_contact: user?.profile.emergency_contact ?? "",
    blood_group: user?.profile.blood_group ?? "",
  });
  const [showAge, setShowAge] = useState(user?.profile.show_age ?? true);
  // Only the fields being edited; the rest shows what is saved.
  const [socials, setSocials] = useState<Partial<Record<hostApi.HostLinkKind, string>>>({});
  const [ratings, setRatings] = useState<Record<string, number>>(
    (user?.profile.fitness_ratings as Record<string, number>) ?? {},
  );
  const [avatarFile, setAvatarFile] = useState<File | null>(null);
  const [themeChoice, setThemeChoice] = useState<ThemeChoice>(() => getStoredTheme() ?? "system");
  const [accentHue, setAccentHueState] = useState<number | null>(() => getStoredAccentHue());
  const [bgHue, setBgHueState] = useState<number | null>(() => getStoredBgHue());

  const linksQuery = useQuery({ queryKey: ["my-host-links"], queryFn: hostApi.listMyLinks });

  const links = linksQuery.data?.items ?? [];
  const savedSocial = (kind: hostApi.HostLinkKind) => links.find((link) => link.kind === kind);
  const otherLinks = links.filter(
    (link) => !SOCIALS.some(({ kind }) => kind === link.kind) || savedSocial(link.kind)?.id !== link.id,
  );

  const saveSocials = useMutation({
    mutationFn: () => hostApi.saveMySocials(socials),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["my-host-links"] });
      void queryClient.invalidateQueries({ queryKey: ["person"] });
      setSocials({});
      toast.success("Links saved. They're on your profile now.");
    },
    onError: (error) =>
      toast.error(
        error instanceof ApiError && error.status === 400
          ? "Check the highlighted link."
          : "Could not save the links.",
      ),
  });

  const addLink = useMutation({
    mutationFn: (link: hostApi.HostLinkInput) => hostApi.createMyLink(link),
    onSuccess: () => {
      setLinkDraft({ kind: "WEBSITE", label: "", value: "" });
      toast.success("Link added to your profile.");
      void queryClient.invalidateQueries({ queryKey: ["my-host-links"] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not add the link."),
  });

  const removeLink = useMutation({
    mutationFn: (id: number) => hostApi.deleteMyLink(id),
    onSuccess: () => {
      toast.success("Link removed.");
      void queryClient.invalidateQueries({ queryKey: ["my-host-links"] });
    },
  });

  const [linkDraft, setLinkDraft] = useState<hostApi.HostLinkInput>({
    kind: "WEBSITE",
    label: "",
    value: "",
  });

  const save = useMutation({
    mutationFn: () => {
      const formData = new FormData();
      formData.append("first_name", form.first_name);
      formData.append("last_name", form.last_name);
      formData.append("profile.display_name", form.display_name);
      formData.append("profile.bio", form.bio);
      formData.append("profile.city", form.city);
      formData.append("profile.state", form.state);
      formData.append("profile.gender", form.gender);
      formData.append("profile.date_of_birth", form.date_of_birth);
      formData.append("profile.show_age", String(showAge));
      formData.append("profile.height_cm", form.height_cm);
      formData.append("profile.weight_kg", form.weight_kg);
      formData.append("profile.trekking_experience", form.trekking_experience);
      formData.append("profile.allergies", form.allergies);
      formData.append("profile.medications", form.medications);
      formData.append("profile.medical_notes", form.medical_notes);
      formData.append("profile.phone", form.phone);
      formData.append("profile.emergency_contact", form.emergency_contact);
      formData.append("profile.blood_group", form.blood_group);
      formData.append("profile.fitness_ratings", JSON.stringify(ratings));
      if (avatarFile) formData.append("profile.avatar", avatarFile);
      return api.updateMe({}, formData);
    },
    onSuccess: async () => {
      await refreshUser();
      setAvatarFile(null);
      toast.success("Profile saved.");
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save the profile."),
  });

  const handleAvatarChange = (file: File | null) => {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      toast.error("Avatar must be under 5 MB.");
      return;
    }
    if (!/\.(png|jpe?g|webp)$/i.test(file.name)) {
      toast.error("Only PNG, JPG, or WebP avatars are supported.");
      return;
    }
    setAvatarFile(file);
    toast.success("Avatar ready — click Save to apply.");
  };

  if (!user) return null;

  const set = (key: keyof typeof form) => (
    event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>,
  ) => setForm((current) => ({ ...current, [key]: event.target.value }));

  const setTab = (key: TabKey) => {
    const next = new URLSearchParams(searchParams);
    if (key === "identity") next.delete("tab");
    else next.set("tab", key);
    setSearchParams(next, { replace: true });
  };

  const avatarUrl = avatarFile
    ? URL.createObjectURL(avatarFile)
    : user.profile.avatar_url;

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6">
      {/* Header + avatar (always visible) */}
      <header className="flex items-center gap-4">
        <Avatar name={form.display_name || user.email} url={avatarUrl} size={72} />
        <div>
          <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] sm:text-4xl text-ink">
            {form.display_name || "Your profile"}
          </h1>
          <p className="text-sm text-muted">{user.email}</p>
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="press rounded-lg border border-line bg-glass-2 px-3 py-1.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
            >
              Change avatar (max 5 MB)
            </button>
            <Link to={`/people/${user.id}`} className="text-[13px] font-semibold text-accent hover:underline">
              View profile
            </Link>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="hidden"
            onChange={(event) => handleAvatarChange(event.target.files?.[0] ?? null)}
          />
        </div>
      </header>

      {/* Tab nav */}
      <nav aria-label="Profile sections" className="sticky top-[5.25rem] z-20">
        <div ref={railRef} className="tab-rail relative">
          {TABS.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => setTab(item.key)}
              aria-current={tab === item.key ? "page" : undefined}
              className="tab-key"
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </div>
      </nav>

      {/* Tab panels */}
      {tab === "identity" ? (
        <div className="rise">
          <GlassCard>
            <SectionTitle icon={<IdentificationCard size={20} />}>Traveller identity</SectionTitle>
            <div className="grid gap-4 sm:grid-cols-2">
              <Input label="First name" value={form.first_name} onChange={set("first_name")} />
              <Input label="Last name" value={form.last_name} onChange={set("last_name")} />
            </div>
            <Input
              label="Display name"
              hint="What other travellers see on member lists."
              value={form.display_name}
              onChange={set("display_name")}
              className="mt-4"
            />
            <Textarea label="Bio" rows={3} value={form.bio} onChange={set("bio")} className="mt-4" />
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <Input label="City" placeholder="Dehradun" value={form.city} onChange={set("city")} />
              <Select label="State / UT" value={form.state} onChange={set("state")}>
                <option value="">Not set</option>
                {INDIAN_STATES.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </Select>
              <Select
                label="Gender (shown on your profile)"
                value={form.gender}
                onChange={set("gender")}
              >
                <option value="">Prefer not to say</option>
                <option value="MALE">Male</option>
                <option value="FEMALE">Female</option>
                <option value="OTHER">Other</option>
              </Select>
              <Input
                label="Date of birth"
                type="date"
                max={new Date().toISOString().slice(0, 10)}
                value={form.date_of_birth}
                onChange={set("date_of_birth")}
                error={fieldError(save.error, "date_of_birth")}
                hint="Kept private and encrypted. Needed to connect with people (18+)."
              />
            </div>
            <label className="mt-4 flex min-h-11 items-center gap-3 text-sm text-ink-2">
              <input type="checkbox" checked={showAge} onChange={(event) => setShowAge(event.target.checked)} />
              Show my age on my profile
              {user.profile.age != null ? ` (${user.profile.age})` : ""}
            </label>
          </GlassCard>
        </div>
      ) : null}

      {tab === "fitness" ? (
        <div className="rise flex flex-col gap-6">
          <GlassCard>
            <SectionTitle icon={<Heartbeat size={20} />}>Fitness & experience</SectionTitle>
            <div className="grid gap-4 sm:grid-cols-3">
              <Input label="Height (cm)" type="number" min="100" max="250" value={form.height_cm} onChange={set("height_cm")} />
              <Input label="Weight (kg)" type="number" min="30" max="200" value={form.weight_kg} onChange={set("weight_kg")} />
              <Select label="Travel experience" value={form.trekking_experience} onChange={set("trekking_experience")}>
                {EXPERIENCE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </div>
            <div className="mt-4">
              <p className="mb-2 text-[12.5px] font-semibold text-ink-2">Self-rating (1-10)</p>
              <div className="grid gap-3 sm:grid-cols-3">
                {RATINGS.map(({ key, label }) => (
                  <div key={key} className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-3 py-2.5">
                    <span className="flex-1 text-sm text-ink-2">{label}</span>
                    <input
                      type="range"
                      min="1"
                      max="10"
                      value={ratings[key] ?? 5}
                      onChange={(event) =>
                        setRatings((current) => ({ ...current, [key]: Number(event.target.value) }))
                      }
                      className="w-24 accent-accent"
                    />
                    <span className="tabular w-6 text-right text-sm font-bold text-accent">
                      {ratings[key] ?? 5}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </GlassCard>

          <GlassCard>
            <SectionTitle icon={<FirstAid size={20} />}>Safety & medical (hosts only)</SectionTitle>
            <p className="-mt-2 mb-4 text-xs text-muted">
              Encrypted at rest. Only the trip hosts (and the platform admin) can see these.
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              <Input label="Phone" icon={<Phone size={16} />} value={form.phone} onChange={set("phone")} />
              <Select label="Blood group" value={form.blood_group} onChange={set("blood_group")}>
                <option value="">Not set</option>
                {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((group) => (
                  <option key={group} value={group}>
                    {group}
                  </option>
                ))}
              </Select>
            </div>
            <Input
              label="Allergies"
              hint="Any food, medication, or environmental allergies."
              value={form.allergies}
              onChange={set("allergies")}
              className="mt-4"
            />
            <Input
              label="Medications"
              hint="Regular medicines or things you carry on trips."
              value={form.medications}
              onChange={set("medications")}
              className="mt-4"
            />
            <Textarea
              label="Medical notes"
              rows={2}
              hint="Asthma, knee issues, anything the host should know on the trail."
              value={form.medical_notes}
              onChange={set("medical_notes")}
              className="mt-4"
            />
            <Input
              label="Emergency contact"
              icon={<Heartbeat size={16} />}
              hint="Name + number of someone we can call if things go sideways."
              value={form.emergency_contact}
              onChange={set("emergency_contact")}
              className="mt-4"
            />
          </GlassCard>
        </div>
      ) : null}

      {tab === "links" ? (
        <div className="rise flex flex-col gap-6">
          <GlassCard>
            <SectionTitle icon={<LinkSimple size={20} />}>Social profiles</SectionTitle>
            <p className="-mt-2 mb-4 text-sm text-ink-2">
              All optional. Whatever you add shows under your bio, so people from your trips can find you.
              If you host, it also shows on your public host page.
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              {SOCIALS.map(({ kind, placeholder }) => (
                <Input
                  key={kind}
                  label={LINK_META[kind].label}
                  icon={LINK_META[kind].icon}
                  placeholder={placeholder}
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  maxLength={300}
                  value={socials[kind] ?? savedSocial(kind)?.value ?? ""}
                  onChange={(event) => setSocials((current) => ({ ...current, [kind]: event.target.value }))}
                  error={fieldError(saveSocials.error, kind)}
                />
              ))}
            </div>
            <div className="mt-5 flex justify-end">
              <Button
                variant="primary"
                className="max-sm:w-full"
                busy={saveSocials.isPending}
                disabled={Object.keys(socials).length === 0}
                onClick={() => saveSocials.mutate()}
              >
                Save social profiles
              </Button>
            </div>
          </GlassCard>

          <GlassCard>
            <SectionTitle icon={<LinkSimple size={20} />}>Other links</SectionTitle>
            <p className="-mt-2 mb-4 text-xs text-muted">
              Phone, WhatsApp and email show only to your connections, unless you host a trip: then they are on
              your public host page.
            </p>
            <div className="flex flex-col gap-2">
              {otherLinks.map((link) => (
                <div key={link.id} className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-2.5">
                  <Badge>{LINK_META[link.kind]?.label ?? link.kind}</Badge>
                  <span className="flex-1 truncate text-sm text-ink">{link.label || link.value}</span>
                  <Button
                    variant="danger"
                    className="min-h-8 px-2"
                    aria-label="Remove link"
                    onClick={() => removeLink.mutate(link.id)}
                  >
                    <TrashSimple size={13} />
                  </Button>
                </div>
              ))}
              <div className="grid gap-2 sm:grid-cols-[auto_minmax(0,1fr)_minmax(0,1fr)_auto]">
                <Select
                  value={linkDraft.kind}
                  onChange={(event) =>
                    setLinkDraft((current) => ({ ...current, kind: event.target.value as hostApi.HostLinkKind }))
                  }
                  className="sm:w-36"
                >
                  {OTHER_KINDS.map((kind) => (
                    <option key={kind} value={kind}>
                      {kind === "OTHER" ? "Other" : LINK_META[kind].label}
                    </option>
                  ))}
                </Select>
                <Input
                  placeholder="Label (optional)"
                  value={linkDraft.label}
                  onChange={(event) => setLinkDraft((current) => ({ ...current, label: event.target.value }))}
                />
                <Input
                  placeholder="Value (@handle, link, +91…)"
                  value={linkDraft.value}
                  onChange={(event) => setLinkDraft((current) => ({ ...current, value: event.target.value }))}
                />
                <Button
                  variant="primary"
                  disabled={!linkDraft.value.trim()}
                  busy={addLink.isPending}
                  onClick={() => addLink.mutate(linkDraft)}
                >
                  Add
                </Button>
              </div>
            </div>
          </GlassCard>
        </div>
      ) : null}

      {tab === "settings" ? (
        <div className="rise">
          <GlassCard>
            <SectionTitle icon={<Sun size={20} />}>
              <span className="text-lg">Appearance</span>
            </SectionTitle>
            <div className="flex flex-wrap gap-2">
              {(
                [
                  ["system", "System default", <Desktop key="d" size={16} />],
                  ["light", "Light", <Sun key="s" size={16} />],
                  ["dark", "Dark", <MoonStars key="m" size={16} />],
                ] as const
              ).map(([value, label, icon]) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={themeChoice === value}
                  onClick={() => {
                    setThemeChoice(value);
                    applyTheme(value);
                  }}
                  className={`press flex items-center gap-2 rounded-full border px-4 py-2.5 text-[13px] font-semibold ${
                    themeChoice === value
                      ? "border-transparent neu-inset text-accent"
                      : "border-line bg-glass-2 text-ink-2 hover:text-ink"
                  }`}
                >
                  {icon}
                  {label}
                </button>
              ))}
            </div>

            {/* Two ring pickers: accent color + background tint (per browser). */}
            <div className="mt-6 grid gap-6 sm:grid-cols-2">
              <div className="flex flex-col items-center gap-3">
                <p className="self-start text-[12.5px] font-semibold text-ink-2">Accent color</p>
                <ColorRing
                  hue={accentHue}
                  label="Accent color hue"
                  previewColor={accentHue === null ? "var(--color-accent)" : `hsl(${accentHue} 72% 45%)`}
                  onPick={(hue) => {
                    setAccentHueState(hue);
                    setAccentHue(hue);
                  }}
                />
                <HueChips
                  hues={ACCENT_PRESET_HUES}
                  activeHue={accentHue}
                  onPick={(hue) => {
                    setAccentHueState(hue);
                    setAccentHue(hue);
                  }}
                  onReset={() => {
                    setAccentHueState(null);
                    setAccentHue(null);
                  }}
                  resetLabel="Default blaze"
                />
              </div>

              <div className="flex flex-col items-center gap-3">
                <p className="self-start text-[12.5px] font-semibold text-ink-2">Background tint</p>
                <ColorRing
                  hue={bgHue}
                  label="Background tint hue"
                  previewColor={bgHue === null ? "var(--color-bg)" : `hsl(${bgHue} 40% 30%)`}
                  onPick={(hue) => {
                    setBgHueState(hue);
                    setBgHue(hue);
                  }}
                />
                <HueChips
                  hues={BG_PRESET_HUES}
                  activeHue={bgHue}
                  onPick={(hue) => {
                    setBgHueState(hue);
                    setBgHue(hue);
                  }}
                  onReset={() => {
                    setBgHueState(null);
                    setBgHue(null);
                  }}
                  resetLabel="Default fog"
                />
              </div>
            </div>
            <p className="mt-3 text-xs text-muted">
              Drag a ring (or use arrow keys) to dial in any hue, saved on this browser only and applied instantly
              across both light and dark themes.
            </p>
          </GlassCard>
        </div>
      ) : null}

      {tab === "notifications" ? (
        <div className="rise">
          <NotificationsCard />
        </div>
      ) : null}

      {/* Save button (always at the bottom) */}
      <div className="flex justify-end">
        {tab === "links" ? null : (
          <Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}>
            <Star size={16} /> Save profile
          </Button>
        )}
      </div>
    </div>
  );
}
