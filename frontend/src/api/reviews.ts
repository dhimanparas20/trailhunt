/**
 * Trip reviews API (public list, participant create, host reply).
 */

import { api } from "./client";

export interface TrekReview {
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

export interface TrekReviewsPage {
  items: TrekReview[];
  total: number;
}

export function listTrekReviews(slug: string) {
  return api<TrekReviewsPage>(`/api/v1/treks/${slug}/reviews/`, { auth: false });
}

export function createTrekReview(
  slug: string,
  payload: { rating: number; comment: string; is_anonymous?: boolean },
  images?: File[],
) {
  const formData = new FormData();
  formData.append("rating", String(payload.rating));
  formData.append("comment", payload.comment);
  formData.append("is_anonymous", String(Boolean(payload.is_anonymous)));
  for (const image of images ?? []) {
    formData.append("images", image);
  }
  return api<TrekReview>(`/api/v1/treks/${slug}/reviews/`, { method: "POST", formData });
}

export function replyToTrekReview(reviewId: number, reply: string) {
  return api<TrekReview>(`/api/v1/reviews/${reviewId}/reply/`, { method: "POST", body: { reply } });
}
