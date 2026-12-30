/**
 * Notification settings: a push toggle and an email toggle per event, grouped by
 * topic, a master row for both, and the browser subscribe/unsubscribe flow
 * handled locally via the service worker.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BellRinging, BellSlash, BellSimpleRinging } from "@phosphor-icons/react";

import * as notificationApi from "../api/notifications";
import { disablePush, enablePush, getPushState, showTestNotification, type PushState } from "../lib/notifications";
import { useAuth } from "../auth/AuthContext";
import { SpamNote } from "../components/SpamNote";
import { useToast } from "../components/Toast";
import { ApiError } from "../api/client";
import { Button, GlassCard, SectionTitle } from "../components/ui";

const GROUPS = [
  { key: "connection", title: "Your connections" },
  { key: "host", title: "When you're hosting" },
  { key: "participant", title: "When you've joined a trip" },
] as const;

interface Channel {
  on: boolean;
  disabled: boolean;
  toggle: () => void;
}

function Switch({ label, channel }: { label: string; channel: Channel }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={channel.on}
      aria-label={label}
      onClick={channel.toggle}
      disabled={channel.disabled}
      className="press flex min-h-11 w-12 shrink-0 items-center justify-center rounded-xl disabled:cursor-not-allowed disabled:opacity-40"
    >
      <span className={`relative h-6 w-11 rounded-full transition-colors ${channel.on ? "bg-accent" : "bg-line-strong"}`}>
        <span
          className={`absolute top-0.5 size-5 rounded-full bg-white shadow transition-all ${channel.on ? "left-[22px]" : "left-0.5"}`}
        />
      </span>
    </button>
  );
}

function ToggleRow({ label, push, email }: { label: string; push: Channel; email: Channel }) {
  return (
    <div className="flex items-center gap-2 rounded-2xl border border-line bg-glass-2 py-1 pr-2 pl-3 sm:gap-4 sm:pl-4">
      <span className="min-w-0 flex-1 py-2 text-sm text-ink-2">{label}</span>
      <Switch label={`${label}: push notification`} channel={push} />
      <Switch label={`${label}: email alert`} channel={email} />
    </div>
  );
}

/** Column names above the two switches, lined up with them. */
function ChannelHeads({ title }: { title: string }) {
  return (
    <div className="flex items-end gap-2 pr-2 pl-1 sm:gap-4">
      <p className="min-w-0 flex-1 text-[12.5px] font-semibold text-ink-2">{title}</p>
      <span className="w-12 text-center text-[11px] font-semibold text-muted">Push</span>
      <span className="w-12 text-center text-[11px] font-semibold text-muted">Email</span>
    </div>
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
    mutationFn: (update: notificationApi.NotificationPatch) => notificationApi.patchNotificationSettings(update),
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
  const emailMaster = data?.email_master ?? true;
  const emailEvents = data?.email_events ?? {};
  const emailOff = !data?.email_available;

  const pushChannel = (key: string, on: boolean, blocked = false): Channel => ({
    on,
    disabled: patch.isPending || blocked,
    toggle: () => patch.mutate({ [key]: !on }),
  });
  const emailChannel = (key: string, on: boolean, blocked = false): Channel => ({
    on,
    disabled: patch.isPending || emailOff || blocked,
    toggle: () => patch.mutate({ email: { [key]: !on } }),
  });
  const subscribed = Boolean(state?.supported && state.permission === "granted" && state.subscribed);

  return (
    <GlassCard className="flex flex-col gap-4">
      <SectionTitle icon={<BellRinging size={20} />}>
        <span className="text-lg">Notifications</span>
      </SectionTitle>
      <p className="-mt-2 text-xs text-muted">
        Choose what reaches you as a push notification (on this browser, even when TrailHunt is
        closed) and what arrives by email. Emails never include private messages.
      </p>

      {data && emailOff ? (
        <p className="rounded-xl border border-line bg-glass-2 px-4 py-3 text-[13px] text-ink-2">
          Email alerts are not available on this server right now.
        </p>
      ) : data && !data.email_verified ? (
        <p className="rounded-xl border border-warn/40 bg-warn/10 px-4 py-3 text-[13px] text-ink">
          Email alerts are only sent to a verified address.{" "}
          <Link to="/verify-email" className="font-semibold text-accent underline">
            Verify your email
          </Link>
        </p>
      ) : data ? (
        <SpamNote what="an alert" />
      ) : null}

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

      {/* Master switches: one per channel */}
      <div className="flex flex-col gap-2">
        <ChannelHeads title="Everything" />
        <ToggleRow
          label="All notifications (master switch)"
          push={pushChannel("master", master)}
          email={emailChannel("master", emailMaster)}
        />
      </div>

      <div className="flex flex-col gap-5">
        {GROUPS.map((group) => (
          <div key={group.key} className="flex flex-col gap-2">
            <ChannelHeads title={group.title} />
            {(data?.groups[group.key] ?? []).map((event) => (
              <ToggleRow
                key={event}
                label={data?.labels[event] ?? event}
                push={pushChannel(event, events[event] ?? true, !master)}
                email={emailChannel(event, emailEvents[event] ?? false, !emailMaster)}
              />
            ))}
          </div>
        ))}
      </div>
    </GlassCard>
  );
}
