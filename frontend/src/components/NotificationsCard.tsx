/**
 * Browser push notification settings: per-event toggles grouped by role
 * (hosting vs joined), a master switch, and the subscribe/unsubscribe flow
 * handled locally via the service worker.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { BellRinging, BellSlash, BellSimpleRinging } from "@phosphor-icons/react";

import * as notificationApi from "../api/notifications";
import { disablePush, enablePush, getPushState, showTestNotification, type PushState } from "../lib/notifications";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import { ApiError } from "../api/client";
import { Button, GlassCard, SectionTitle } from "../components/ui";

const HOST_LABELS: Record<string, string> = {
  join_request: "Someone requests to join your trip",
  new_member: "Someone joins via your link or code",
  host_question: "New question on your trip",
  chat_message: "New private chat message",
  new_review: "You receive a new review",
};

const PARTICIPANT_LABELS: Record<string, string> = {
  request_approved: "Your join request is approved",
  announcement: "Host posts an announcement",
  chat_message: "New private chat message",
  reply_on_my_question: "Someone answers your question",
  new_poll: "New poll on a trip you're in",
  new_expense: "New expense logged on your trip",
  trip_update: "A trip you're in changes status",
};

function ToggleRow({
  label,
  enabled,
  onToggle,
  busy,
}: {
  label: string;
  enabled: boolean;
  onToggle: () => void;
  busy: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={enabled}
      aria-label={label}
      onClick={onToggle}
      disabled={busy}
      className="press flex w-full items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3 text-left hover:border-line-strong"
    >
      <span className="flex-1 text-sm text-ink-2">{label}</span>
      <span
        className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${enabled ? "bg-accent" : "bg-line-strong"}`}
      >
        <span
          className={`absolute top-0.5 size-5 rounded-full bg-white shadow transition-all ${enabled ? "left-[22px]" : "left-0.5"}`}
        />
      </span>
    </button>
  );
}

export function NotificationsCard() {
  const { user } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [state, setState] = useState<PushState | null>(null);

  const settings = useQuery({
    queryKey: ["notification-settings"],
    queryFn: () => notificationApi.getNotificationSettings(),
    enabled: Boolean(user),
  });

  useEffect(() => {
    void getPushState().then(setState);
  }, []);

  const subscribe = useMutation({
    mutationFn: () => enablePush(),
    onSuccess: async () => {
      toast.success("Browser notifications enabled — welcome aboard! 🔔");
      setState(await getPushState());
      void queryClient.invalidateQueries({ queryKey: ["notification-settings"] });
      void showTestNotification().catch(() => null);
    },
    onError: (error) =>
      toast.error(error instanceof Error ? error.message : "Could not enable notifications."),
  });

  const unsubscribe = useMutation({
    mutationFn: () => disablePush(),
    onSuccess: async () => {
      toast.success("Notifications disabled on this device.");
      setState(await getPushState());
    },
  });

  const patch = useMutation({
    mutationFn: (update: Record<string, boolean>) => notificationApi.patchNotificationSettings(update),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["notification-settings"] });
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Could not save the setting."),
  });

  if (!user) return null;

  const data = settings.data;
  const master = data?.master ?? true;
  const events = data?.events ?? {};
  const hostEvents = data?.groups.host ?? Object.keys(HOST_LABELS);
  const participantEvents = data?.groups.participant ?? Object.keys(PARTICIPANT_LABELS);
  const subscribed = Boolean(state?.supported && state.permission === "granted" && state.subscribed);

  return (
    <GlassCard className="flex flex-col gap-4">
      <SectionTitle icon={<BellRinging size={20} />}>
        <span className="text-lg">Browser notifications</span>
      </SectionTitle>
      <p className="-mt-2 text-xs text-muted">
        Get pinged on this device even when TrailHunt is closed — chats, polls, approvals,
        announcements and more. Saved per browser; nothing is emailed or texted.
      </p>

      {/* Master enable + subscription state */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
        <div className="min-w-0">
          <p className="flex items-center gap-2 text-sm font-semibold text-ink">
            {subscribed ? <BellSimpleRinging size={16} className="text-on" /> : <BellSlash size={16} className="text-muted" />}
            {subscribed ? "Active on this device" : "Off on this device"}
          </p>
          <p className="mt-0.5 text-xs text-muted">
            {state?.iosNeedsInstall
              ? "iPhone/iPad Safari can't do web push inside the browser tab — but the installed Home Screen app can."
              : state?.supported === false
                ? "This browser doesn't support web push."
                : subscribed
                  ? "Tap Test to preview how a crew update looks."
                  : "The browser will ask for permission — allow it once."}
          </p>
        </div>
        <div className="flex gap-2">
          {state?.iosNeedsInstall ? (
            <span className="self-center text-xs font-semibold text-muted">Add to Home Screen first ↓</span>
          ) : subscribed ? (
            <>
              <Button variant="secondary" className="min-h-9 px-3.5" onClick={() => void showTestNotification()}>
                Test
              </Button>
              <Button variant="danger" className="min-h-9 px-3.5" busy={unsubscribe.isPending} onClick={() => unsubscribe.mutate()}>
                Disable
              </Button>
            </>
          ) : (
            <Button
              variant="primary"
              className="min-h-9 px-3.5"
              busy={subscribe.isPending}
              disabled={state?.supported === false}
              onClick={() => subscribe.mutate()}
            >
              Enable notifications
            </Button>
          )}
        </div>
      </div>

      {/* iOS: push only works from the installed Home Screen app — show how. */}
      {state?.iosNeedsInstall ? (
        <div className="rounded-xl border border-info/30 bg-info/10 px-4 py-3 text-sm leading-relaxed text-ink-2">
          <p className="font-semibold text-ink">Add TrailHunt to your Home Screen</p>
          <ol className="mt-1.5 ml-4 list-decimal space-y-1 text-[13px]">
            <li>Tap the <span className="font-semibold">Share</span> button in Safari's address bar</li>
            <li>Scroll down and choose <span className="font-semibold">Add to Home Screen</span></li>
            <li>Open TrailHunt from the Home Screen icon</li>
            <li>Come back here and tap <span className="font-semibold">Enable notifications</span></li>
          </ol>
        </div>
      ) : null}

      {/* Master switch */}
      <ToggleRow
        label="All notifications (master switch)"
        enabled={master}
        busy={patch.isPending}
        onToggle={() => patch.mutate({ master: !master })}
      />

      <div className={`flex flex-col gap-5 ${master ? "" : "pointer-events-none opacity-40"}`}>
        {/* Host-oriented events */}
        <div className="flex flex-col gap-2">
          <p className="text-[12.5px] font-semibold text-ink-2">When you're hosting</p>
          {hostEvents.map((event) => (
            <ToggleRow
              key={event}
              label={HOST_LABELS[event] ?? event}
              enabled={events[event] ?? true}
              busy={patch.isPending}
              onToggle={() => patch.mutate({ [event]: !(events[event] ?? true) })}
            />
          ))}
        </div>

        {/* Participant-oriented events */}
        <div className="flex flex-col gap-2">
          <p className="text-[12.5px] font-semibold text-ink-2">When you've joined a trip</p>
          {participantEvents.map((event) => (
            <ToggleRow
              key={event}
              label={PARTICIPANT_LABELS[event] ?? event}
              enabled={events[event] ?? true}
              busy={patch.isPending}
              onToggle={() => patch.mutate({ [event]: !(events[event] ?? true) })}
            />
          ))}
        </div>
      </div>
    </GlassCard>
  );
}
