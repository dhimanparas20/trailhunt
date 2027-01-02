/**
 * Auth + account endpoints (the backend never leaks other users'
 * emails/phones; Identity lives in client.ts and is re-exported here).
 */

import { currentSubscription } from "../lib/notifications";
import { allPages, api, query, tokens, type Identity, type Page } from "./client";
import type { ConnectionState } from "./connections";

export type { Identity };

export interface Profile {
  display_name: string;
  bio: string;
  avatar: File | null;
  avatar_url: string | null;
  city: string;
  state: string;
  /** "" = prefer not to say; MALE / FEMALE / OTHER. Always public. */
  gender: string;
  /** ISO date, only ever sent to its owner. */
  date_of_birth: string | null;
  /** Whether others see my age. */
  show_age: boolean;
  age: number | null;
  height_cm: number | null;
  weight_kg: number | null;
  trekking_experience: string;
  fitness_ratings: Record<string, number>;
  allergies: string;
  medications: string;
  medical_notes: string;
  phone: string;
  emergency_contact: string;
  blood_group: string;
}

export interface Me {
  id: number;
  email: string;
  email_verified?: boolean;
  /** False on a server without mail settings. */
  email_available?: boolean;
  first_name: string;
  last_name: string;
  profile: Profile;
}

export interface AuthResult extends Me {
  access: string;
  refresh: string;
}

export function register(payload: {
  email: string;
  password: string;
  password_confirm: string;
  first_name?: string;
  last_name?: string;
  display_name?: string;
  /** Optional at signup (email form; Google sign-in users set it in Profile). */
  gender?: string;
  date_of_birth: string;
}) {
  return api<AuthResult>("/api/v1/auth/register/", { method: "POST", body: payload, auth: false });
}

export function login(email: string, password: string) {
  return api<{ access: string; refresh: string }>("/api/token/", {
    method: "POST",
    body: { email, password },
    auth: false,
  });
}

export function loginWithGoogle(credential: string) {
  return api<AuthResult>("/api/v1/auth/google/", {
    method: "POST",
    body: { credential },
    auth: false,
  });
}

export function fetchMe() {
  return api<Me>("/api/v1/users/me/");
}

export function updateMe(patch: Record<string, unknown>, formData?: FormData) {
  if (formData) {
    return api<Me>("/api/v1/users/me/", { method: "PATCH", formData });
  }
  return api<Me>("/api/v1/users/me/", { method: "PATCH", body: patch });
}

export function changePassword(payload: {
  current_password: string;
  new_password: string;
  new_password_confirm: string;
}) {
  return api<{ message: string; access: string; refresh: string }>("/api/v1/users/me/password/", {
    method: "POST",
    body: payload,
  });
}

/** Signs out here at once, then tells the API when it can be reached. */
export function logout() {
  const refresh = tokens.refresh;
  tokens.clear();
  if (refresh) void endSession(refresh);
}

/** Revokes the session and stops push on this browser, for the next person using it. */
async function endSession(refresh: string) {
  const subscription = await currentSubscription().catch(() => null);
  try {
    await api<void>("/api/v1/auth/logout/", {
      method: "POST",
      body: { refresh, ...(subscription ? { push_endpoint: subscription.endpoint } : {}) },
      auth: false,
      keepalive: true,
    });
  } catch {
    // The API still has this browser on file: cut push here instead.
    if (!tokens.refresh) await subscription?.unsubscribe().catch(() => false);
  }
}

/* --------------------------------- treks --------------------------------- */

/** The crew by gender; `unset` prefers not to say. */
export interface GenderCountsData {
  male: number;
  female: number;
  other: number;
  unset: number;
}

export interface TrekPublic {
  slug: string;
  title: string;
  description: string;
  location: string;
  state: string;
  start_date: string | null;
  end_date: string | null;
  kind: "TREK" | "TRIP";
  trip_type: string;
  difficulty: "EASY" | "MODERATE" | "HARD" | "EXTREME";
  status: "DRAFT" | "PLANNING" | "CONFIRMED" | "ONGOING" | "COMPLETED" | "CANCELLED";
  cost_estimate: string | null;
  currency: string;
  /** "lat,lng" destination pin set by the host on the trip form's map. */
  map_location: string;
  auto_accept: boolean;
  require_health_info: boolean;
  require_personal_info: boolean;
  gender_policy: GenderPolicy;
  cover_image_url: string | null;
  /** Small version of the cover for cards. */
  cover_thumbnail_url?: string | null;
  host_id: number;
  host_name: string;
  host_avatar: string | null;
  member_count: number;
  gender_counts: GenderCountsData;
  spots_left: number | null;
  avg_rating: string | null;
  review_count: number;
}

/** One host-curated showcase image (view + download for members). */
export interface TripHighlight {
  id: number;
  image_url: string | null;
  video_url: string | null;
  is_video: boolean;
  caption: string;
  created_at: string;
}

/** Public trip preview: host-chosen sections (visibility toggles). */
export interface PublicTrekDetail extends TrekPublic {
  show_itinerary: boolean;
  show_announcements: boolean;
  show_shared_items: boolean;
  show_personal_items: boolean;
  show_highlights: boolean;
  show_polls: boolean;
  show_members: boolean;
  cost_includes: string[];
  links: (TrekLink & { is_public?: boolean })[];
  announcements: { id: number; author_name: string; author_avatar: string | null; body: string; created_at: string }[];
  itinerary_days: {
    day_number: number;
    date: string | null;
    title: string;
    description: string;
    altitude_m: number | null;
    distance_km: string | null;
    stay: string;
  }[];
  shared_items: { name: string; category: string; quantity: string; notes: string; done: boolean }[];
  personal_items: { name: string; category: string; notes: string }[];
  /** Totals only; empty unless the host made polls public. */
  polls: { id: number; question: string; closed: boolean; options: { id: number; text: string; votes: number }[] }[];
  /** Empty unless the host made the member list public. */
  members: { display_name: string; avatar_url: string | null; gender: string; is_host: boolean }[];
  /** A host removed me: joining needs their approval. */
  removed_me: boolean;
  highlights: TripHighlight[];
}

export interface TrekLink {
  id: number;
  kind: "WHATSAPP" | "DRIVE" | "MAPS" | "OTHER";
  label: string;
  url: string;
  is_public?: boolean;
  created_at: string;
}

export interface TrekDetail extends TrekPublic {
  /** Off: only hosts start polls. */
  allow_member_polls: boolean;
  meeting_point: string;
  max_participants: number | null;
  is_listed: boolean;
  is_full: boolean;
  cost_includes: string[];
  show_itinerary: boolean;
  show_announcements: boolean;
  show_shared_items: boolean;
  show_personal_items: boolean;
  show_highlights: boolean;
  show_polls: boolean;
  show_members: boolean;
  highlights: TripHighlight[];
  view_count: number;
  share_count: number;
  links: TrekLink[];
  join_code: string | null;
  join_url: string | null;
  my_role: string | null;
  is_host: boolean;
  is_platform_admin: boolean;
  counts: { days: number; general_items: number; questions: number; expenses: number };
}

export interface MyTrek {
  role: "HOST" | "PARTICIPANT" | "HELD";
  joined_at: string;
  open_requests: number;
  trek: TrekPublic;
}

export function listPublicTreks(params: {
  difficulty?: string;
  status?: string;
  /** One or many states — repeated ?state=… params. */
  state?: string[];
  kind?: string;
  trip_type?: string;
  min_cost?: string;
  max_cost?: string;
  hide_completed?: boolean;
  upcoming?: boolean;
  q?: string;
  sort?: string;
  page?: number;
  page_size?: number;
}) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) {
      for (const entry of value) if (entry) search.append(key, entry);
    } else {
      search.set(key, String(value));
    }
  }
  const encoded = search.toString();
  return api<Page<TrekPublic>>(`/api/v1/treks/public/${encoded ? `?${encoded}` : ""}`);
}

/** `fromSearch` feeds the popular ranking. Sent with auth so hosts' own visits don't count. */
export function getPublicTrek(slug: string, fromSearch = false) {
  return api<PublicTrekDetail>(`/api/v1/treks/public/${slug}/${fromSearch ? "?via=search" : ""}`);
}

/** Open upcoming trips ranked by visits and searches over the last 7 days. */
export function listPopularTreks(limit: number) {
  return api<Page<TrekPublic>>(`/api/v1/treks/public/popular/?page_size=${limit}`);
}

export function listMyTrekMemberships(params: { role?: string; state?: string }) {
  return allPages<MyTrek>(`/api/v1/me/treks/${query(params)}`);
}

/* ------------------------------ Leave / inquiries ------------------------ */

export function leaveTrek(slug: string, reason: string) {
  return api<{ message: string; reason: string }>(`/api/v1/treks/${slug}/members/leave/`, {
    method: "POST",
    body: { reason },
  });
}

export interface TrekInquiry {
  id: number;
  trek_title: string;
  trek_slug: string;
  sender_id: number;
  sender_name: string;
  sender_avatar: string | null;
  body: string;
  host_reply: string;
  replied_by_name: string | null;
  replied_at: string | null;
  created_at: string;
}

export function listInquiries(slug: string) {
  return allPages<TrekInquiry>(`/api/v1/treks/${slug}/inquiries/`);
}

export function createInquiry(slug: string, body: string) {
  return api<TrekInquiry>(`/api/v1/treks/${slug}/inquiries/`, { method: "POST", body: { body } });
}

export function replyToInquiry(slug: string, id: number, reply: string) {
  return api<TrekInquiry>(`/api/v1/treks/${slug}/inquiries/${id}/reply/`, {
    method: "PATCH",
    body: { host_reply: reply },
  });
}

export function getTrek(slug: string) {
  return api<TrekDetail>(`/api/v1/treks/${slug}/`);
}

export interface TrekWrite {
  title: string;
  description?: string;
  location?: string;
  state?: string;
  meeting_point?: string;
  start_date?: string | null;
  end_date?: string | null;
  kind?: "TREK" | "TRIP";
  trip_type?: string;
  difficulty?: string;
  status?: string;
  is_listed?: boolean;
  show_itinerary?: boolean;
  show_announcements?: boolean;
  show_shared_items?: boolean;
  show_personal_items?: boolean;
  show_highlights?: boolean;
  show_polls?: boolean;
  show_members?: boolean;
  allow_member_polls?: boolean;
  max_participants?: number | null;
  cost_estimate?: number | string | null;
  cost_includes?: string[];
  currency?: string;
}

/** Multipart body for a trek with a cover. Lists must go as JSON text:
    `String(["a", "b"])` gives `a,b`, which the API rejects. */
function trekFormData(payload: Partial<TrekWrite>, coverImage: File): FormData {
  const formData = new FormData();
  for (const [key, value] of Object.entries(payload)) {
    if (Array.isArray(value)) formData.append(key, JSON.stringify(value));
    else formData.append(key, value === null ? "" : String(value));
  }
  formData.append("cover_image", coverImage);
  return formData;
}

export function createTrek(payload: TrekWrite, coverImage?: File | null) {
  if (coverImage) {
    const formData = trekFormData(payload, coverImage);
    return api<TrekDetail>("/api/v1/treks/", { method: "POST", formData });
  }
  return api<TrekDetail>("/api/v1/treks/", { method: "POST", body: payload });
}

export function updateTrek(slug: string, payload: Partial<TrekWrite>, coverImage?: File | null) {
  if (coverImage) {
    const formData = trekFormData(payload, coverImage);
    return api<TrekDetail>(`/api/v1/treks/${slug}/`, { method: "PATCH", formData });
  }
  return api<TrekDetail>(`/api/v1/treks/${slug}/`, { method: "PATCH", body: payload });
}

export function deleteTrek(slug: string) {
  return api<void>(`/api/v1/treks/${slug}/`, { method: "DELETE" });
}

export function getTrekSummary(slug: string) {
  return api<{
    unread_messages: number;
    open_polls: number;
    newest_poll_at: string | null;
    pending_requests?: number;
  }>(`/api/v1/treks/${slug}/summary/`);
}

/* ------------------------------- highlights ------------------------------- */

export function listHighlights(slug: string) {
  return allPages<TripHighlight>(`/api/v1/treks/${slug}/highlights/`);
}

export function createHighlight(slug: string, media: File, caption: string, isVideo = false) {
  const formData = new FormData();
  formData.append(isVideo ? "video" : "image", media);
  formData.append("caption", caption);
  return api<TripHighlight>(`/api/v1/treks/${slug}/highlights/`, { method: "POST", formData });
}

export function updateHighlight(slug: string, id: number, patch: { caption?: string }) {
  return api<TripHighlight>(`/api/v1/treks/${slug}/highlights/${id}/`, { method: "PATCH", body: patch });
}

export function deleteHighlight(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/highlights/${id}/`, { method: "DELETE" });
}

export type GenderPolicy = "ANY" | "FEMALE" | "MALE";

/** What the person agreed to show the hosts. */
export interface JoinConsent {
  shareHealth: boolean;
  sharePersonal: boolean;
}

export interface JoinRequirements {
  trek_title: string;
  host_name: string;
  already_member: boolean;
  require_health_info: boolean;
  require_personal_info: boolean;
  /** My empty profile fields among the required ones. */
  missing: string[];
  /** A host removed me: the code no longer works, I have to ask. */
  removed: boolean;
  request_open: boolean;
  gender_policy: GenderPolicy;
  /** My gender rules me out of a women-only or men-only trip. */
  gender_blocked: boolean;
}

export function getJoinRequirements(source: { code: string } | { trek: string }) {
  return api<JoinRequirements>(`/api/v1/join-requirements/?${new URLSearchParams(source)}`);
}

export function joinViaCode(code: string, consent: JoinConsent) {
  return api<{ trek: TrekDetail; joined: boolean; redirect: string }>(`/api/v1/join/${code}/`, {
    method: "POST",
    body: { share_health_info: consent.shareHealth, share_personal_info: consent.sharePersonal },
  });
}

/* ------------------------------ join requests ---------------------------- */

export interface PersonalDetails {
  full_name: string;
  gender: string;
  age: number | null;
  city: string;
  state: string;
}

export interface JoinRequest {
  id: number;
  user_id: number;
  display_name: string;
  avatar_url: string | null;
  message: string;
  share_health_info: boolean;
  /** Set when they agreed to show it to the hosts. */
  personal: PersonalDetails | null;
  status: "PENDING" | "WAITLISTED" | "APPROVED" | "REJECTED" | "WITHDRAWN";
  decided_note: string;
  created_at: string;
  decided_at: string | null;
  trek_title: string;
  trek_slug: string;
  /** Private trips have no public page to link to. */
  trek_is_listed: boolean;
  /** Host list only: they were removed from this trip earlier. */
  was_removed: boolean;
}

/** One question waiting for a host: from the trip's Q&A, or asked before joining. */
export interface HostQuestion {
  kind: "TRIP" | "JOINING";
  id: number;
  trek_slug: string;
  trek_title: string;
  user_id: number;
  display_name: string;
  avatar_url: string | null;
  body: string;
  created_at: string;
}

export interface HostInbox {
  requests: (JoinRequest & { trek_is_full: boolean })[];
  requests_total: number;
  questions: HostQuestion[];
  questions_total: number;
}

/** What waits for my answer on every active trip I host, oldest first (up to 50 each). */
export function getHostInbox() {
  return api<HostInbox>("/api/v1/me/host-inbox/");
}

/** After being removed: ask to come back with the join code (private trips too). */
export function requestRejoin(code: string, message: string, consent: JoinConsent) {
  return api<JoinRequest>("/api/v1/join-requests/", {
    method: "POST",
    body: {
      code,
      message,
      share_health_info: consent.shareHealth,
      share_personal_info: consent.sharePersonal,
    },
  });
}

export function requestJoin(slug: string, message: string, consent: JoinConsent) {
  return api<JoinRequest>("/api/v1/join-requests/", {
    method: "POST",
    body: {
      trek: slug,
      message,
      share_health_info: consent.shareHealth,
      share_personal_info: consent.sharePersonal,
    },
  });
}

export function withdrawJoinRequest(requestId: number) {
  return api<JoinRequest>("/api/v1/join-requests/", {
    method: "POST",
    body: { withdraw: requestId },
  });
}

export function listMyJoinRequests() {
  return allPages<JoinRequest>("/api/v1/join-requests/");
}

export function listJoinRequests(slug: string, page = 1) {
  return api<Page<JoinRequest>>(`/api/v1/treks/${slug}/join-requests/${query({ page })}`);
}

export function decideJoinRequest(
  slug: string,
  id: number,
  action: "approve" | "reject",
  note?: string,
) {
  return api<JoinRequest>(`/api/v1/treks/${slug}/join-requests/${id}/decide/`, {
    method: "POST",
    body: { action, note: note ?? "" },
  });
}

/* --------------------------------- members -------------------------------- */

export interface TrekMemberRow {
  user_id: number;
  display_name: string;
  bio: string;
  gender: string;
  city: string;
  state: string;
  avatar_url: string | null;
  is_creator: boolean;
  connection: ConnectionState | null;
  role: "HOST" | "PARTICIPANT" | "HELD";
  joined_at: string;
}

export function listMembers(slug: string, page = 1) {
  return api<Page<TrekMemberRow>>(`/api/v1/treks/${slug}/members/${query({ page })}`);
}

/** Everyone on the trip, for pickers. */
export function listAllMembers(slug: string) {
  return allPages<TrekMemberRow>(`/api/v1/treks/${slug}/members/`);
}

export function removeMember(slug: string, userId: number) {
  return api<void>(`/api/v1/treks/${slug}/members/${userId}/`, { method: "DELETE" });
}

export function promoteMember(slug: string, userId: number) {
  return api<TrekMemberRow>(`/api/v1/treks/${slug}/members/${userId}/promote/`, { method: "POST" });
}

export function demoteMember(slug: string, userId: number) {
  return api<TrekMemberRow>(`/api/v1/treks/${slug}/members/${userId}/demote/`, { method: "POST" });
}

export function getMemberHealth(slug: string, userId: number) {
  return api<MemberHealth>(`/api/v1/treks/${slug}/members/${userId}/health/`);
}

export interface MemberHealth {
  user_id: number;
  display_name: string;
  /** Whether the safety fields below were shared; absent otherwise. */
  consented: boolean;
  personal: PersonalDetails | null;
  trekking_experience?: string;
  fitness_ratings?: Record<string, number>;
  height_cm?: number | null;
  weight_kg?: number | null;
  blood_group?: string;
  allergies?: string;
  medications?: string;
  medical_notes?: string;
  phone?: string;
  emergency_contact?: string;
}

export function holdMember(slug: string, userId: number) {
  return api<TrekMemberRow>(`/api/v1/treks/${slug}/members/${userId}/hold/`, { method: "POST" });
}

export function activateMember(slug: string, userId: number) {
  return api<TrekMemberRow>(`/api/v1/treks/${slug}/members/${userId}/activate/`, { method: "POST" });
}

/* ----------------------------- links & notices --------------------------- */

export function listLinks(slug: string) {
  return allPages<TrekLink>(`/api/v1/treks/${slug}/links/`);
}

export function createLink(slug: string, link: { kind: string; label: string; url: string; is_public?: boolean }) {
  return api<TrekLink>(`/api/v1/treks/${slug}/links/`, { method: "POST", body: link });
}

export function updateLink(slug: string, id: number, patch: { is_public?: boolean }) {
  return api<TrekLink>(`/api/v1/treks/${slug}/links/${id}/`, { method: "PATCH", body: patch });
}

export function deleteLink(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/links/${id}/`, { method: "DELETE" });
}

export interface Announcement {
  id: number;
  author_name: string;
  author_avatar: string | null;
  body: string;
  created_at: string;
}

export function listAnnouncements(slug: string, page = 1) {
  return api<Page<Announcement>>(`/api/v1/treks/${slug}/announcements/${query({ page })}`);
}

export function createAnnouncement(slug: string, body: string) {
  return api<Announcement>(`/api/v1/treks/${slug}/announcements/`, { method: "POST", body: { body } });
}

export function deleteAnnouncement(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/announcements/${id}/`, { method: "DELETE" });
}
