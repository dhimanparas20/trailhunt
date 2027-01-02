/** People, connections (friends), private chat and the in-app activity list. */

import { api, query, type Page } from "./client";
import type { HostLink } from "./host";

export interface PersonCard {
  user_id: number;
  display_name: string;
  avatar_url: string | null;
  gender: string;
  city: string;
  state: string;
}

export interface ConnectionState {
  /** "unavailable": they can't be asked (blocked, or not open to requests). */
  status: "none" | "sent" | "received" | "connected" | "declined" | "unavailable" | "self";
  message: string;
  since: string | null;
  /** When "declined": the day I may ask again. */
  retry_at: string | null;
}

export interface Person extends PersonCard {
  bio: string;
  /** null when not set or hidden by the person. */
  age: number | null;
  trekking_experience: string;
  is_host: boolean;
  links: HostLink[];
  stats: { trips: number; hosted: number; connections: number };
  mutual: { total: number; people: PersonCard[] };
  common_treks: { slug: string; title: string }[];
  joined_at: string;
  connection: ConnectionState;
}

type StateResult = { connection: ConnectionState };

export function getPerson(userId: number | string) {
  return api<Person>(`/api/v1/people/${userId}/`);
}

export function connect(userId: number, message = "") {
  return api<StateResult>(`/api/v1/people/${userId}/connect/`, { method: "POST", body: { message } });
}

/** Withdraw my request, or disconnect. */
export function removeConnection(userId: number) {
  return api<StateResult>(`/api/v1/people/${userId}/connect/`, { method: "DELETE" });
}

export function respond(userId: number, accept: boolean) {
  return api<StateResult>(`/api/v1/people/${userId}/respond/`, { method: "POST", body: { accept } });
}

export function blockPerson(userId: number) {
  return api<void>(`/api/v1/people/${userId}/block/`, { method: "POST" });
}

export function unblockPerson(userId: number) {
  return api<void>(`/api/v1/people/${userId}/block/`, { method: "DELETE" });
}

/* ------------------------------- connections ------------------------------ */

export type RequestBox = "received" | "sent" | "declined";

export interface ConnectionRequest {
  user: PersonCard;
  message: string;
  requested_at: string;
  responded_at: string | null;
  sent_by_me: boolean;
  connection: ConnectionState;
}

export interface ConnectionSummary {
  requests: number;
  unread_messages: number;
  unread_activity: number;
  /** Join requests and questions waiting on the trips I host. */
  hosting: number;
}

export function listConnections(q: string, page: number) {
  return api<Page<PersonCard>>(`/api/v1/connections/${query({ q, page })}`);
}

export function listRequests(box: RequestBox, page: number) {
  return api<Page<ConnectionRequest>>(`/api/v1/connections/requests/${query({ box, page })}`);
}

export function listSuggestions() {
  return api<{ items: (PersonCard & { shared_trips: number })[] }>("/api/v1/connections/suggestions/");
}

export function listBlocked() {
  return api<Page<PersonCard>>("/api/v1/connections/blocked/?page_size=100");
}

export function getSummary() {
  return api<ConnectionSummary>("/api/v1/connections/summary/");
}

/* ----------------------------------- chat --------------------------------- */

export interface ChatRow {
  user: PersonCard;
  unread: number;
  last_message: string;
  last_deleted: boolean;
  last_mine: boolean;
  last_at: string;
}

export interface ChatMessage {
  id: number;
  mine: boolean;
  body: string;
  deleted: boolean;
  reply_to: { id: number; mine: boolean; body: string } | null;
  read: boolean;
  created_at: string;
}

export interface ChatThread {
  partner: PersonCard;
  can_send: boolean;
  has_more: boolean;
  items: ChatMessage[];
}

export function listChats(page: number) {
  return api<Page<ChatRow>>(`/api/v1/connections/chats/${query({ page })}`);
}

export function getChat(userId: number | string, limit: number) {
  return api<ChatThread>(`/api/v1/connections/chats/${userId}/${query({ limit })}`);
}

export function sendChat(userId: number | string, body: string, replyTo?: number) {
  return api<ChatMessage>(`/api/v1/connections/chats/${userId}/`, {
    method: "POST",
    body: { body, ...(replyTo ? { reply_to: replyTo } : {}) },
  });
}

export function unsendChat(userId: number | string, messageId: number) {
  return api<ChatMessage>(`/api/v1/connections/chats/${userId}/${messageId}/`, { method: "DELETE" });
}

/* --------------------------------- activity ------------------------------- */

export interface ActivityRow {
  id: number;
  event: string;
  title: string;
  body: string;
  url: string;
  read: boolean;
  created_at: string;
}

export function listActivity(page: number) {
  return api<Page<ActivityRow>>(`/api/v1/notifications/${query({ page })}`);
}

export function markActivityRead() {
  return api<{ read: number }>("/api/v1/notifications/", { method: "POST" });
}
