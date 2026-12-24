/** Password reset and email verification with one-time codes. */

import { api } from "./client";

interface Sent {
  message: string;
  /** Seconds before another code may be asked for. */
  retry_after?: number;
}

export function requestPasswordReset(email: string) {
  return api<Sent>("/api/v1/auth/password/reset/", { method: "POST", body: { email }, auth: false });
}

export function confirmPasswordReset(payload: {
  email: string;
  code: string;
  new_password: string;
  new_password_confirm: string;
}) {
  return api<{ message: string }>("/api/v1/auth/password/reset/confirm/", {
    method: "POST",
    body: payload,
    auth: false,
  });
}

export function sendVerificationCode() {
  return api<Sent & { email_verified: boolean }>("/api/v1/users/me/email/verify/send/", { method: "POST" });
}

export function verifyEmail(code: string) {
  return api<{ message: string; email_verified: boolean }>("/api/v1/users/me/email/verify/", {
    method: "POST",
    body: { code },
  });
}
