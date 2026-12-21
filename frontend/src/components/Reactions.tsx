/**
 * Emoji reactions: the famous five (+heart) as a toggle bar, shared by
 * Q&A replies and direct chat messages.
 */

import { useMutation, useQueryClient } from "@tanstack/react-query";

import * as interactions from "../api/interactions";
import { ApiError } from "../api/client";
import { useToast } from "./Toast";

export const EMOJI_BAR = interactions.EMOJIS;

export function EmojiBar({
  slug,
  target,
  id,
  reactions,
  onDone,
}: {
  slug: string;
  target: "reply" | "message";
  id: number;
  reactions: { emoji: string; count: number; mine: boolean }[];
  /** Called after any toggle so the caller can refresh its list. */
  onDone?: () => void;
}) {
  const toast = useToast();
  const queryClient = useQueryClient();

  const toggle = useMutation({
    mutationFn: (emoji: interactions.EmojiKey) =>
      interactions.toggleReaction(slug, target, id, emoji),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: [target === "reply" ? "questions" : "thread", slug] });
      onDone?.();
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Could not save the reaction."),
  });

  const byKey = new Map(reactions.map((row) => [row.emoji, row]));

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {EMOJI_BAR.map((emoji) => {
        const state = byKey.get(emoji.key);
        return (
          <button
            key={emoji.key}
            type="button"
            aria-label={state?.mine ? `Remove ${emoji.label}` : emoji.label}
            title={emoji.label}
            disabled={toggle.isPending}
            onClick={() => toggle.mutate(emoji.key)}
            className={`press flex items-center gap-1 rounded-full border px-2.5 py-1 text-[12.5px] font-semibold transition-colors ${
              state?.mine
                ? "border-accent/50 bg-accent/15 text-accent"
                : "border-line bg-glass-2 text-ink-2 hover:border-line-strong hover:text-ink"
            }`}
          >
            <span aria-hidden>{emoji.symbol}</span>
            {state && state.count > 0 ? <span className="tabular">{state.count}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
