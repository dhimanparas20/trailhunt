/**
 * Host public profile + links + reviews API.
 */

import { api, type Page } from "./client";
import type { TrekPublic } from "./auth";

export type HostLinkKind =
  | "WEBSITE"
  | "INSTAGRAM"
  | "YOUTUBE"
  | "FACEBOOK"
  | "LINKEDIN"
  | "TIKTOK"
  | "X"
  | "WHATSAPP"
  | "EMAIL"
  | "PHONE"
  | "OTHER";

export interface HostLink {
  id: number;
  kind: HostLinkKind;
  label: string;
  value: string;
}

export interface HostReview {
  id: number;
  author: { user_id: number; display_name: string; avatar_url: string | null } | null;
  is_anonymous: boolean;
  rating: number;
  comment: string;
  host_reply: string;
  images: string[];
  trek_title: string | null;
  created_at: string;
}

export interface HostProfile {
  user_id: number;
  display_name: string;
  avatar_url: string | null;
  bio: string;
  links: HostLink[];
  stats: {
    treks_hosted: number;
    avg_rating: string | null;
    review_count: number;
  };
  treks: TrekPublic[];
  reviews: Page<HostReview>;
  can_review: boolean;
  is_my_profile: boolean;
}

export function getHostProfile(userId: number | string, page = 1) {
  return api<HostProfile>(`/api/v1/hosts/${userId}/${page ? `?page=${page}` : ""}`);
}

export function listMyLinks() {
  return api<Page<HostLink>>(`/api/v1/users/me/links/?page_size=100`);
}

export interface HostLinkInput {
  kind: HostLinkKind;
  label: string;
  value: string;
}

export function createMyLink(link: HostLinkInput) {
  return api<HostLink>("/api/v1/users/me/links/", { method: "POST", body: link });
}

export function deleteMyLink(id: number) {
  return api<void>(`/api/v1/users/me/links/${id}/`, { method: "DELETE" });
}

/** One entry per site: a blank value removes it, sites left out stay as they are. */
export function saveMySocials(socials: Partial<Record<HostLinkKind, string>>) {
  return api<{ items: HostLink[] }>("/api/v1/users/me/socials/", { method: "PUT", body: socials });
}

export function createReview(
  hostId: number | string,
  payload: { rating: number; comment: string; trek?: string | null; is_anonymous?: boolean },
  images?: File[],
) {
  const formData = new FormData();
  formData.append("rating", String(payload.rating));
  formData.append("comment", payload.comment);
  formData.append("is_anonymous", String(Boolean(payload.is_anonymous)));
  if (payload.trek) formData.append("trek", payload.trek);
  for (const image of images ?? []) {
    formData.append("images", image);
  }
  return api<HostReview>(`/api/v1/hosts/${hostId}/reviews/`, { method: "POST", formData });
}

export function replyToReview(reviewId: number, reply: string) {
  return api<HostReview>(`/api/v1/reviews/${reviewId}/reply/`, { method: "POST", body: { reply } });
}
