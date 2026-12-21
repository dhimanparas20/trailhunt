/** Profile: display name, bio, avatar, safety fields, public host links, theme. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Desktop, Heartbeat, IdentificationCard, LinkSimple, MoonStars, Phone, Sun, Star, TrashSimple } from "@phosphor-icons/react";

import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import * as api from "../api/auth";
import * as hostApi from "../api/host";
import { ApiError } from "../api/client";
import { applyTheme, getStoredTheme, type ThemeChoice } from "../lib/theme";
import { Badge, Button, GlassCard, Input, SectionTitle, Select, Textarea, Avatar } from "../components/ui";

export function Profile() {
  const { user, refreshUser } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);

  const [form, setForm] = useState({
    first_name: user?.first_name ?? "",
    last_name: user?.last_name ?? "",
    display_name: user?.profile.display_name ?? "",
    bio: user?.profile.bio ?? "",
    phone: user?.profile.phone ?? "",
    emergency_contact: user?.profile.emergency_contact ?? "",
    blood_group: user?.profile.blood_group ?? "",
  });
  const [avatarFile, setAvatarFile] = useState<File | null>(null);
  const [themeChoice, setThemeChoice] = useState<ThemeChoice>(() => getStoredTheme());

  const linksQuery = useQuery({ queryKey: ["my-host-links"], queryFn: hostApi.listMyLinks });

  const addLink = useMutation({
    mutationFn: (link: hostApi.HostLinkInput) => hostApi.createMyLink(link),
    onSuccess: () => {
      setLinkDraft({ kind: "WEBSITE", label: "", value: "" });
      toast.success("Link added to your host profile.");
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
      formData.append("profile.phone", form.phone);
      formData.append("profile.emergency_contact", form.emergency_contact);
      formData.append("profile.blood_group", form.blood_group);
      if (avatarFile) formData.append("profile.avatar", avatarFile);
      return api.updateMe({}, formData);
    },
    onSuccess: async () => {
      await refreshUser();
      toast.success("Profile saved.");
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save the profile."),
  });

  if (!user) return null;

  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6">
      <header className="flex items-center gap-4">
        <Avatar
          name={form.display_name || user.email}
          url={avatarFile ? URL.createObjectURL(avatarFile) : user.profile.avatar_url}
          size={72}
        />
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-ink">{form.display_name || "Your profile"}</h1>
          <p className="text-sm text-muted">{user.email}</p>
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="press mt-2 rounded-lg border border-line bg-glass-2 px-3 py-1.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
          >
            Change avatar
          </button>
          <input
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="hidden"
            onChange={(event) => setAvatarFile(event.target.files?.[0] ?? null)}
          />
        </div>
      </header>

      <GlassCard>
        <SectionTitle icon={<IdentificationCard size={20} />}>Trekker identity</SectionTitle>
        <div className="grid gap-4 sm:grid-cols-2">
          <Input label="First name" value={form.first_name} onChange={set("first_name")} />
          <Input label="Last name" value={form.last_name} onChange={set("last_name")} />
        </div>
        <Input
          label="Display name"
          hint="What other participants see on member lists."
          value={form.display_name}
          onChange={set("display_name")}
          className="mt-4"
        />
        <Textarea label="Bio" rows={3} value={form.bio} onChange={set("bio")} className="mt-4" />
      </GlassCard>

      <GlassCard>
        <SectionTitle icon={<Phone size={20} />}>Safety (organizers only)</SectionTitle>
        <p className="-mt-2 mb-4 text-xs text-muted">
          Encrypted at rest. Only the trek organizers (and the platform admin) can see these.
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
          label="Emergency contact"
          icon={<Heartbeat size={16} />}
          hint="Name + number of someone we can call if things go sideways."
          value={form.emergency_contact}
          onChange={set("emergency_contact")}
          className="mt-4"
        />
      </GlassCard>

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
                  ? "border-accent/40 bg-accent/15 text-accent"
                  : "border-line bg-glass-2 text-ink-2 hover:text-ink"
              }`}
            >
              {icon}
              {label}
            </button>
          ))}
        </div>
      </GlassCard>

      <GlassCard>
        <SectionTitle icon={<LinkSimple size={20} />}>Public host links</SectionTitle>
        <p className="-mt-2 mb-4 text-xs text-muted">
          Shown on your public host profile. Phones and emails stay encrypted at rest; publishing
          them is your choice.
        </p>
        <div className="flex flex-col gap-2">
          {(linksQuery.data?.items ?? []).map((link) => (
            <div key={link.id} className="flex items-center gap-3 rounded-xl border border-line bg-glass-2 px-4 py-2.5">
              <Badge tone="on">{link.kind}</Badge>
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
          <div className="grid gap-2 sm:grid-cols-[auto,1fr,1fr,auto]">
            <Select
              value={linkDraft.kind}
              onChange={(event) => setLinkDraft((current) => ({ ...current, kind: event.target.value as hostApi.HostLinkKind }))}
              className="sm:w-36"
            >
              {["WEBSITE", "INSTAGRAM", "YOUTUBE", "X", "WHATSAPP", "EMAIL", "PHONE", "OTHER"].map((kind) => (
                <option key={kind} value={kind}>
                  {kind}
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

      <div className="flex justify-end">
        <Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}>
          <Star size={16} /> Save profile
        </Button>
      </div>
    </div>
  );
}
