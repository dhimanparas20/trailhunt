/**
 * NotificationPrompt: the soft "turn on notifications" banner shown on the
 * landing page. Chrome/Safari require a user click before the browser's
 * permission prompt can appear, so this banner IS that gesture surface —
 * it renders immediately on load for signed-in users who haven't decided.
 */

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { BellSimpleRinging, X } from "@phosphor-icons/react";

import { enablePush, getPushState } from "../lib/notifications";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "./Toast";
import { Button } from "./ui";

const DISMISS_KEY = "trailhunt-notif-dismissed";

export function NotificationPrompt() {
  const { user } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [show, setShow] = useState(false);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    // Only for signed-in users whose permission is still "default"
    // (never asked — not granted, not denied, not dismissed before).
    if (!user) {
      setChecked(true);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        if (localStorage.getItem(DISMISS_KEY) === "1") return;
        const state = await getPushState();
        if (!cancelled) setShow(state.supported && state.permission === "default");
      } finally {
        if (!cancelled) setChecked(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [user]);

  const enable = useMutation({
    mutationFn: () => enablePush(),
    onSuccess: () => {
      toast.success("Notifications on — see you on the trail! 🔔");
      setShow(false);
      void queryClient.invalidateQueries({ queryKey: ["notification-settings"] });
    },
    onError: (error) =>
      toast.error(error instanceof Error ? error.message : "Could not enable notifications."),
  });

  if (!checked || !show) return null;

  return (
    <div className="notification-prompt rise glass fixed inset-x-3 bottom-[calc(max(0.75rem,env(safe-area-inset-bottom))+5.25rem)] z-40 mx-auto flex max-w-2xl items-center gap-3 rounded-2xl border border-accent/30 px-4 py-3 shadow-lg md:bottom-6 md:right-6 md:left-auto md:max-w-md">
      <BellSimpleRinging size={22} className="shrink-0 text-accent" weight="fill" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-ink">Never miss a crew update</p>
        <p className="text-xs text-muted max-sm:hidden">Chats, approvals, polls — right on your device.</p>
      </div>
      <Button
        variant="primary"
        className="min-h-9 shrink-0 px-3.5"
        busy={enable.isPending}
        onClick={() => enable.mutate()}
      >
        Turn on
      </Button>
      <button
        type="button"
        aria-label="Dismiss notification prompt"
        onClick={() => {
          try {
            localStorage.setItem(DISMISS_KEY, "1");
          } catch {
            /* storage blocked — just hide for this session */
          }
          setShow(false);
        }}
        className="press shrink-0 rounded-lg p-1.5 text-muted hover:text-ink"
      >
        <X size={14} />
      </button>
    </div>
  );
}
