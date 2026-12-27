/** Someone's profile: who they are, their links, and the way to connect. */

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, DotsThree, MapPin, Mountains, PencilSimple, Prohibit, Star, UserMinus, UsersThree } from "@phosphor-icons/react";

import { ApiError } from "../api/client";
import * as people from "../api/connections";
import { useToast } from "../components/Toast";
import { ConnectButton, GenderTag, PersonAvatar, placeOf, useRefreshConnections } from "../components/people";
import { SocialLinks } from "../components/SocialLinks";
import { Avatar, Badge, Button, ConfirmDialog, Dialog, EmptyState, GlassCard, LoadError, SectionTitle, Skeleton } from "../components/ui";
import { EXPERIENCE_LABELS, formatDate } from "../lib/format";

export function PersonProfile() {
  const { userId = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const refresh = useRefreshConnections();
  const [dialog, setDialog] = useState<"menu" | "disconnect" | "block" | null>(null);

  const { data: person, isLoading, error, isFetching, refetch } = useQuery({
    queryKey: ["person", userId],
    queryFn: () => people.getPerson(userId),
    retry: false,
  });

  const onError = (err: unknown) => toast.error(err instanceof ApiError ? err.message : "That didn't work.");
  const disconnect = useMutation({
    mutationFn: () => people.removeConnection(Number(userId)),
    onSuccess: () => {
      setDialog(null);
      toast.success("Disconnected.");
      refresh();
    },
    onError,
  });
  const block = useMutation({
    mutationFn: () => people.blockPerson(Number(userId)),
    onSuccess: () => {
      toast.success("Blocked. You can undo this under Connections.");
      refresh();
      navigate("/connections?tab=friends", { replace: true });
    },
    onError,
  });

  if (isLoading) {
    return (
      <div className="mx-auto flex max-w-3xl flex-col gap-5">
        <Skeleton className="h-72" />
        <Skeleton className="h-32" />
      </div>
    );
  }
  if (!person) {
    const missing = error instanceof ApiError && error.status === 404;
    return (
      <div className="mx-auto max-w-3xl">
        {missing ? (
          <EmptyState
            icon={<UsersThree size={26} />}
            title="This profile isn't available"
            note="Profiles open to people on the same trip, to connections, and to hosts they've asked to join."
          />
        ) : (
          <LoadError title="Couldn't load this profile" busy={isFetching} onRetry={() => void refetch()} />
        )}
      </div>
    );
  }

  const state = person.connection;
  const isSelf = state.status === "self";
  const place = placeOf(person);

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5">
      <div className="flex items-center justify-between">
        <button
          type="button"
          onClick={() => (window.history.state?.idx > 0 ? navigate(-1) : navigate("/connections"))}
          className="press flex min-h-11 items-center gap-2 rounded-xl pr-3 text-sm font-semibold text-ink-2 hover:text-ink"
        >
          <ArrowLeft size={17} /> Back
        </button>
        {isSelf ? null : (
          <button
            type="button"
            aria-label="More options"
            onClick={() => setDialog("menu")}
            className="press flex size-11 items-center justify-center rounded-full bg-glass-2 text-ink-2 hover:text-ink"
          >
            <DotsThree size={24} weight="bold" />
          </button>
        )}
      </div>

      <GlassCard className="rise">
        <div className="flex items-center gap-5 pt-3">
          <PersonAvatar person={person} size={84} host={person.is_host} />
          <dl className="grid flex-1 grid-cols-3 gap-1 text-center">
            <Count value={person.stats.trips} label="Trips" />
            <Count value={person.stats.hosted} label="Hosted" />
            <Count value={person.stats.connections} label="Friends" />
          </dl>
        </div>

        <h1 className="mt-5 text-2xl font-extrabold tracking-[-0.02em] break-words text-ink sm:text-3xl">
          {person.display_name}
        </h1>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <GenderTag gender={person.gender} age={person.age} />
          {person.is_host ? <Badge tone="warn">👑 Trip host</Badge> : null}
          {EXPERIENCE_LABELS[person.trekking_experience] ? (
            <Badge>
              <Mountains size={12} /> {EXPERIENCE_LABELS[person.trekking_experience]}
            </Badge>
          ) : null}
        </div>
        {place ? (
          <p className="mt-3 flex items-center gap-1.5 text-sm text-ink-2">
            <MapPin size={15} className="shrink-0 text-accent" /> {place}
          </p>
        ) : null}
        <p className="mt-3 text-[15px] leading-relaxed break-words whitespace-pre-line text-ink-2">
          {person.bio || (isSelf ? "Add a short bio so people know who they're travelling with." : "No bio yet.")}
        </p>
        <SocialLinks links={person.links} className="mt-4" />

        {person.mutual.total > 0 ? (
          <div className="mt-4 flex items-center gap-3 text-sm text-ink-2">
            <span className="flex -space-x-2">
              {person.mutual.people.map((mutual) => (
                <Avatar key={mutual.user_id} name={mutual.display_name} url={mutual.avatar_url} size={28} />
              ))}
            </span>
            <span className="min-w-0">
              Friends with {person.mutual.people[0].display_name}
              {person.mutual.total > 1 ? ` and ${person.mutual.total - 1} more you know` : ""}
            </span>
          </div>
        ) : null}

        {state.status === "received" ? (
          <div className="well mt-5 rounded-2xl p-4">
            <p className="text-sm font-semibold text-ink">{person.display_name} wants to connect</p>
            {state.message ? <p className="mt-1 text-sm break-words text-ink-2">"{state.message}"</p> : null}
          </div>
        ) : null}

        <div className="mt-5 flex flex-wrap gap-3">
          {isSelf ? (
            <Button variant="primary" className="flex-1" onClick={() => navigate("/profile")}>
              <PencilSimple size={17} /> Edit profile
            </Button>
          ) : (
            <ConnectButton person={person} state={state} full />
          )}
          {person.is_host ? (
            <Button className="flex-1 px-4" onClick={() => navigate(`/host/${person.user_id}`)}>
              <Star size={17} /> Trips & reviews
            </Button>
          ) : null}
        </div>
        {isSelf ? (
          <p className="mt-3 text-center text-xs text-muted">This is how your profile looks to others.</p>
        ) : null}
      </GlassCard>

      {person.common_treks.length > 0 ? (
        <GlassCard>
          <SectionTitle icon={<Mountains size={19} />}>Trips you share</SectionTitle>
          <ul className="flex flex-col gap-2">
            {person.common_treks.map((trek) => (
              <li key={trek.slug}>
                <Link
                  to={`/trek/${trek.slug}`}
                  className="press flex min-h-11 items-center rounded-2xl bg-glass-2 px-4 py-2.5 text-sm font-semibold text-ink"
                >
                  <span className="truncate">{trek.title}</span>
                </Link>
              </li>
            ))}
          </ul>
        </GlassCard>
      ) : null}

      <p className="text-center text-xs text-muted">
        On TrailHunt since {formatDate(person.joined_at)}
        {state.status === "connected" && state.since ? ` · friends since ${formatDate(state.since)}` : ""}
      </p>

      {dialog === "menu" ? (
        <Dialog title={person.display_name} onClose={() => setDialog(null)}>
          <div className="mt-4 flex flex-col gap-3">
            {state.status === "connected" ? (
              <Button full onClick={() => setDialog("disconnect")}>
                <UserMinus size={17} /> Disconnect
              </Button>
            ) : null}
            <Button full variant="danger" onClick={() => setDialog("block")}>
              <Prohibit size={17} /> Block
            </Button>
          </div>
        </Dialog>
      ) : null}
      <ConfirmDialog
        open={dialog === "disconnect"}
        title={`Disconnect from ${person.display_name}?`}
        note="You won't be able to message each other. Your chat stays readable, and they aren't notified."
        confirmLabel="Disconnect"
        danger
        busy={disconnect.isPending}
        onConfirm={() => disconnect.mutate()}
        onCancel={() => setDialog(null)}
      />
      <ConfirmDialog
        open={dialog === "block"}
        title={`Block ${person.display_name}?`}
        note="You won't see each other's profile or chat, and any connection ends. You both stay on shared trips. They aren't notified."
        confirmLabel="Block"
        danger
        busy={block.isPending}
        onConfirm={() => block.mutate()}
        onCancel={() => setDialog(null)}
      />
    </div>
  );
}

function Count({ value, label }: { value: number; label: string }) {
  return (
    <div className="flex flex-col-reverse">
      <dt className="text-xs font-semibold text-muted">{label}</dt>
      <dd className="tabular text-xl font-bold text-ink">{value}</dd>
    </div>
  );
}
