/**
 * People kit: gender tag, avatar with a gender ring and host crown, and the
 * connect button with its dialogs. Used wherever a person shows up.
 */

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import {
  ChatCircleDots,
  Check,
  Clock,
  GenderFemale,
  GenderMale,
  GenderNonbinary, Question,
  UserPlus,
  X,
} from "@phosphor-icons/react";

import { updateMe, type GenderCountsData, type GenderPolicy } from "../api/auth";
import { ApiError, fieldError } from "../api/client";
import * as people from "../api/connections";
import { useAuth } from "../auth/AuthContext";
import { formatDate, GENDER_POLICY_LABELS } from "../lib/format";
import { useToast } from "./Toast";
import { Avatar, Badge, Button, ConfirmDialog, GlassCard, Input, Textarea } from "./ui";

/* --------------------------------- identity -------------------------------- */

const GENDERS: Record<string, { label: string; icon: React.ReactNode; tag: string; ring: string }> = {
  MALE: {
    label: "Male",
    icon: <GenderMale size={13} weight="bold" />,
    tag: "bg-male/15 text-male",
    ring: "ring-male/70",
  },
  FEMALE: {
    label: "Female",
    icon: <GenderFemale size={13} weight="bold" />,
    tag: "bg-female/15 text-female",
    ring: "ring-female/70",
  },
  OTHER: {
    label: "Other",
    icon: <GenderNonbinary size={13} weight="bold" />,
    tag: "bg-other/15 text-other",
    ring: "ring-other/70",
  },
};

/** How many men, women and others are in a crew. Men and women always show,
    zero included; the rest only when there is someone to count. */
/** "Women only" / "Men only"; nothing when everyone can join. */
export function GenderPolicyBadge({ policy }: { policy: GenderPolicy }) {
  if (policy !== "FEMALE" && policy !== "MALE") return null;
  const Icon = policy === "FEMALE" ? GenderFemale : GenderMale;
  return (
    <Badge tone={policy === "FEMALE" ? "danger" : "info"}>
      <Icon size={13} weight="bold" /> {GENDER_POLICY_LABELS[policy]}
    </Badge>
  );
}

export function GenderCounts({ counts, className = "" }: { counts: GenderCountsData; className?: string }) {
  const parts = [
    { key: "male", count: counts.male, label: "male", tone: "text-male", icon: <GenderMale size={14} weight="bold" />, show: true },
    { key: "female", count: counts.female, label: "female", tone: "text-female", icon: <GenderFemale size={14} weight="bold" />, show: true },
    { key: "other", count: counts.other, label: "other", tone: "text-other", icon: <GenderNonbinary size={14} weight="bold" />, show: counts.other > 0 },
    { key: "unset", count: counts.unset, label: "not shared", tone: "text-muted", icon: <Question size={14} weight="bold" />, show: counts.unset > 0 },
  ].filter((part) => part.show);
  const text = parts.map((part) => `${part.count} ${part.label}`).join(", ");
  return (
    <span
      role="img"
      aria-label={text}
      title={text}
      className={`inline-flex items-center gap-2 text-[13px] font-semibold whitespace-nowrap ${className}`}
    >
      {parts.map((part) => (
        <span key={part.key} className={`tabular inline-flex items-center gap-0.5 ${part.tone}`}>
          {part.icon}
          {part.count}
        </span>
      ))}
    </span>
  );
}

/** Icon + word + color, so color is never the only signal. */
export function GenderTag({ gender, age }: { gender: string; age?: number | null }) {
  const meta = GENDERS[gender];
  const text = [meta?.label ?? "Gender not shared", age].filter(Boolean).join(", ");
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11.5px] font-semibold whitespace-nowrap ${
        meta?.tag ?? "bg-glass-3 text-muted"
      }`}
    >
      {meta?.icon}
      {text}
    </span>
  );
}

export function PersonAvatar({
  person,
  size = 48,
  host = false,
}: {
  person: { display_name: string; avatar_url: string | null; gender: string };
  size?: number;
  host?: boolean;
}) {
  return (
    <span
      className={`relative inline-flex shrink-0 rounded-full ring-2 ring-offset-2 ring-offset-panel ${
        host ? "ring-warn" : (GENDERS[person.gender]?.ring ?? "ring-line-strong")
      }`}
    >
      <Avatar name={person.display_name} url={person.avatar_url} size={size} />
      {host ? (
        <span
          aria-hidden="true"
          className="absolute left-1/2 -translate-x-1/2 -rotate-6 leading-none drop-shadow"
          style={{ fontSize: size * 0.42, top: size * -0.36 }}
        >
          👑
        </span>
      ) : null}
    </span>
  );
}

export function placeOf(person: { city: string; state: string }) {
  return [person.city, person.state].filter(Boolean).join(", ");
}

/* ---------------------------------- dialog --------------------------------- */

export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className="scrim"
      onClick={(event) => {
        // Portaled clicks still bubble through React: keep them off card links.
        event.stopPropagation();
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <GlassCard className="rise w-full max-w-sm">
        <div className="flex items-start justify-between gap-3">
          <p className="text-lg font-bold text-ink">{title}</p>
          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            className="press -mt-2 -mr-2 flex size-11 shrink-0 items-center justify-center rounded-xl text-muted hover:text-ink"
          >
            <X size={17} />
          </button>
        </div>
        {children}
      </GlassCard>
    </div>,
    document.body,
  );
}

/* --------------------------------- connect --------------------------------- */

/** Refetch everything that shows a connection state. */
export function useRefreshConnections() {
  const queryClient = useQueryClient();
  return () => {
    for (const key of ["connections", "person", "members"]) {
      void queryClient.invalidateQueries({ queryKey: [key] });
    }
  };
}

const errorText = (error: unknown, fallback: string) =>
  fieldError(error, "date_of_birth") ?? (error instanceof ApiError ? error.message : fallback);

/**
 * The one connect control. Shows what can happen next with this person:
 * Connect, Requested (tap to withdraw), Accept / Decline, or Message.
 */
export function ConnectButton({
  person,
  state,
  full = false,
}: {
  person: { user_id: number; display_name: string };
  state: people.ConnectionState | null | undefined;
  /** Stretch to the row (profile header); lists use the compact size. */
  full?: boolean;
}) {
  const navigate = useNavigate();
  const toast = useToast();
  const { user } = useAuth();
  const refresh = useRefreshConnections();
  const [dialog, setDialog] = useState<"connect" | "accept" | "withdraw" | null>(null);

  const withdraw = useMutation({
    mutationFn: () => people.removeConnection(person.user_id),
    onSuccess: () => {
      setDialog(null);
      toast.success("Request withdrawn.");
      refresh();
    },
    onError: (error) => toast.error(errorText(error, "Could not withdraw the request.")),
  });
  const respond = useMutation({
    mutationFn: (accept: boolean) => people.respond(person.user_id, accept),
    onSuccess: (_, accept) => {
      toast.success(accept ? `You're connected with ${person.display_name}. Say hello!` : "Request declined.");
      refresh();
    },
    onError: (error) => {
      toast.error(errorText(error, "Could not answer the request."));
      refresh();
    },
  });

  if (!state || state.status === "self" || state.status === "unavailable") return null;

  const size = full ? "flex-1 px-4" : "px-4 text-sm";
  const needsAge = user?.profile.age == null;

  return (
    <>
      {state.status === "none" ? (
        <Button
          variant={full ? "primary" : "secondary"}
          className={`${size} ${full ? "" : "!text-accent"}`}
          onClick={() => setDialog("connect")}
        >
          <UserPlus size={17} weight="bold" /> Connect
        </Button>
      ) : state.status === "sent" ? (
        <Button className={size} onClick={() => setDialog("withdraw")}>
          <Clock size={17} /> Requested
        </Button>
      ) : state.status === "received" ? (
        <span className={`flex gap-2 ${full ? "min-w-0 flex-1" : ""}`}>
          <Button
            variant="primary"
            className={size}
            busy={respond.isPending && respond.variables}
            disabled={respond.isPending}
            onClick={() => (needsAge ? setDialog("accept") : respond.mutate(true))}
          >
            <Check size={17} weight="bold" /> Accept
          </Button>
          <Button
            className={size}
            busy={respond.isPending && !respond.variables}
            disabled={respond.isPending}
            onClick={() => respond.mutate(false)}
          >
            Decline
          </Button>
        </span>
      ) : state.status === "connected" ? (
        <Button
          variant={full ? "primary" : "secondary"}
          className={size}
          onClick={() => navigate(`/connections/chat/${person.user_id}`)}
        >
          <ChatCircleDots size={17} /> Message
        </Button>
      ) : (
        <p className="self-center text-xs text-muted">
          Request declined. You can ask again after {formatDate(state.retry_at)}.
        </p>
      )}

      {dialog === "connect" || dialog === "accept" ? (
        <ConnectDialog
          person={person}
          accepting={dialog === "accept"}
          needsAge={needsAge}
          onClose={() => setDialog(null)}
        />
      ) : null}
      <ConfirmDialog
        open={dialog === "withdraw"}
        title="Withdraw your request?"
        note={`${person.display_name} will no longer see it.`}
        confirmLabel="Withdraw"
        danger
        busy={withdraw.isPending}
        onConfirm={() => withdraw.mutate()}
        onCancel={() => setDialog(null)}
      />
    </>
  );
}

/** Send a request with an optional note. Asks for a missing birth date on the
    spot, so Google sign-ups don't have to leave the page. */
function ConnectDialog({
  person,
  accepting,
  needsAge,
  onClose,
}: {
  person: { user_id: number; display_name: string };
  accepting: boolean;
  needsAge: boolean;
  onClose: () => void;
}) {
  const toast = useToast();
  const { refreshUser } = useAuth();
  const refresh = useRefreshConnections();
  const [note, setNote] = useState("");
  const [born, setBorn] = useState("");
  const [error, setError] = useState("");
  // Fixed on open: saving the birth date must not remove the field mid-submit.
  const [askAge] = useState(needsAge);

  const submit = useMutation({
    mutationFn: async () => {
      if (askAge) {
        await updateMe({ profile: { date_of_birth: born } });
        await refreshUser();
      }
      return accepting ? people.respond(person.user_id, true) : people.connect(person.user_id, note.trim());
    },
    onSuccess: ({ connection }) => {
      toast.success(
        connection.status === "connected"
          ? `You're connected with ${person.display_name}. Say hello!`
          : `Request sent to ${person.display_name}.`,
      );
      onClose();
      refresh();
    },
    onError: (err) => setError(errorText(err, "That didn't work. Please try again.")),
  });

  return (
    <Dialog title={accepting ? "Accept the request" : `Connect with ${person.display_name}`} onClose={onClose}>
      <p className="mt-1 text-sm text-ink-2">
        {accepting
          ? "One quick thing before you connect."
          : "They'll see your profile and can accept or decline. Once connected, you can chat."}
      </p>
      <form
        className="mt-4 flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          setError("");
          submit.mutate();
        }}
      >
        {askAge ? (
          <Input
            label="Your date of birth"
            type="date"
            required
            max={new Date().toISOString().slice(0, 10)}
            value={born}
            onChange={(event) => setBorn(event.target.value)}
            hint="Connections are for people aged 18 and over. Others only ever see your age."
          />
        ) : null}
        {accepting ? null : (
          <Textarea
            label="Add a note (optional)"
            rows={3}
            maxLength={200}
            placeholder="Hey! We're on the same trip…"
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        )}
        {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
        <Button type="submit" variant="primary" full busy={submit.isPending}>
          {accepting ? "Accept" : "Send request"}
        </Button>
      </form>
    </Dialog>
  );
}
