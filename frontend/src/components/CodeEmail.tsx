/** Shared by the reset and verification screens: code field and resend timer. */

import { useEffect, useState, type InputHTMLAttributes } from "react";

import { Input } from "./ui";

export function CodeInput({ error, ...rest }: InputHTMLAttributes<HTMLInputElement> & { error?: string }) {
  return (
    <Input
      {...rest}
      label="6-digit code"
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern="\d{6}"
      title="The 6 digits from the email"
      maxLength={6}
      required
      placeholder="000000"
      error={error}
    />
  );
}

/** Seconds left before "resend" works again, and a way to start the wait. */
export function useCooldown(): [number, (seconds?: number) => void] {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (left <= 0) return;
    const timer = window.setTimeout(() => setLeft((value) => value - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [left]);
  return [left, (seconds = 60) => setLeft(seconds)];
}
