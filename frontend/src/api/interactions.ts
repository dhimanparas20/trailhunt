/**
 * Interactions API: polls, host↔member private chat, emoji reactions.
 * All endpoints are trek-scoped and require membership.
 */

import { api } from "./client";

export type EmojiKey =
  | "HEART"
  | "LIKE"
  | "SMILE"
  | "WOW"
  | "PARTY"
  | "ANGRY"
  // Legacy keys — kept for typing old reactions already stored server-side.
  | "CRY"
  | "SAD";

export const EMOJIS: { key: EmojiKey; symbol: string; label: string }[] = [
  { key: "HEART", symbol: "❤️", label: "Heart" },
  { key: "LIKE", symbol: "👍", label: "Like" },
  { key: "SMILE", symbol: "😄", label: "Smile" },
  { key: "WOW", symbol: "😮", label: "Wow" },
  { key: "PARTY", symbol: "🎉", label: "Party" },
  { key: "ANGRY", symbol: "😡", label: "Angry" },
];

export interface PollVoteEntry {
  user: { user_id: number; display_name: string; avatar_url: string | null };
  mine: boolean;
}

export interface PollOption {
  id: number;
  text: string;
  sort_order: number;
  votes: PollVoteEntry[];
}

export interface Poll {
  id: number;
  question: string;
  allow_multiple: boolean;
  is_anonymous: boolean;
  closed: boolean;
  closes_at: string | null;
  is_mine: boolean;
  created_by: { user_id: number; display_name: string; avatar_url: string | null };
  options: PollOption[];
  my_votes: number[];
  created_at: string;
}

export function listPolls(slug: string) {
  return api<{ items: Poll[] }>(`/api/v1/treks/${slug}/polls/`);
}

export function createPoll(
  slug: string,
  payload: {
    question: string;
    options: string[];
    allow_multiple: boolean;
    is_anonymous?: boolean;
    closes_at?: string | null;
  },
) {
  return api<Poll>(`/api/v1/treks/${slug}/polls/`, { method: "POST", body: payload });
}

export function votePoll(slug: string, pollId: number, optionIds: number[]) {
  return api<Poll>(`/api/v1/treks/${slug}/polls/${pollId}/vote/`, {
    method: "POST",
    body: { option_ids: optionIds },
  });
}

export function closePoll(slug: string, pollId: number) {
  return api<Poll>(`/api/v1/treks/${slug}/polls/${pollId}/close/`, { method: "POST" });
}

export function reopenPoll(slug: string, pollId: number) {
  return api<Poll>(`/api/v1/treks/${slug}/polls/${pollId}/reopen/`, { method: "POST" });
}

export function deletePoll(slug: string, pollId: number) {
  return api<void>(`/api/v1/treks/${slug}/polls/${pollId}/`, { method: "DELETE" });
}

/* ---------------------------------- chat ---------------------------------- */

export interface DirectMessage {
  id: number;
  sender: { user_id: number; display_name: string; avatar_url: string | null };
  body: string;
  deleted: boolean;
  reply_preview: { id: number; sender: string; body: string } | null;
  reactions: { emoji: string; count: number; mine: boolean }[];
  created_at: string;
}

export interface Conversation {
  user: { user_id: number; display_name: string; avatar_url: string | null };
  is_host: boolean;
  unread: number;
  last_message: string;
  last_message_from: string;
  last_message_at: string | null;
}

export function listConversations(slug: string) {
  return api<{ items: Conversation[] }>(`/api/v1/treks/${slug}/chat/`);
}

export function getThread(slug: string, userPk: number) {
  return api<{ partner: Conversation["user"]; items: DirectMessage[] }>(
    `/api/v1/treks/${slug}/chat/${userPk}/`,
  );
}

export function sendMessage(slug: string, userPk: number, body: string, replyTo?: number) {
  const payload: Record<string, unknown> = { body };
  if (replyTo) payload.reply_to = replyTo;
  return api<DirectMessage>(`/api/v1/treks/${slug}/chat/${userPk}/`, {
    method: "POST",
    body: payload,
  });
}

export function unsendMessage(slug: string, messageId: number) {
  return api<DirectMessage>(`/api/v1/treks/${slug}/chat/0/`, {
    method: "POST",
    body: { unsend: true, id: messageId },
  });
}

/* -------------------------------- reactions ------------------------------- */

export function toggleReaction(
  slug: string,
  target: "reply" | "message",
  id: number,
  emoji: EmojiKey,
) {
  return api<{ removed: boolean }>(`/api/v1/treks/${slug}/react/`, {
    method: "POST",
    body: { target, id, emoji },
  });
}
