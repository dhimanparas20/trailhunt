/**
 * Notifications API: VAPID key, per-event settings, push subscriptions.
 */

import { api } from "./client";

export interface NotificationSettings {
  master: boolean;
  events: Record<string, boolean>;
  groups: { connection: string[]; host: string[]; participant: string[] };
  /** What each event means, in words. */
  labels: Record<string, string>;
}

export function getPublicKey() {
  return api<{ public_key: string }>("/api/v1/notifications/public-key/", { auth: false });
}

export function getNotificationSettings() {
  return api<NotificationSettings>("/api/v1/notifications/settings/");
}

export function patchNotificationSettings(patch: Record<string, boolean>) {
  return api<NotificationSettings>("/api/v1/notifications/settings/", {
    method: "PATCH",
    body: patch,
  });
}

export function registerSubscription(subscription: PushSubscriptionJSON) {
  return api<{ id: number; created: boolean }>("/api/v1/notifications/subscriptions/", {
    method: "POST",
    body: subscription,
  });
}

export function unregisterSubscription(endpoint: string) {
  return api<{ deleted: number }>(`/api/v1/notifications/subscriptions/?endpoint=${encodeURIComponent(endpoint)}`, {
    method: "DELETE",
  });
}
