/** A dismissible nudge for accounts whose email is not verified yet. */

import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { EnvelopeSimple, X } from "@phosphor-icons/react";

import { useAuth } from "../auth/AuthContext";

const DISMISSED = "trailhunt-verify-dismissed";

export function VerifyEmailBanner() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const [dismissed, setDismissed] = useState(() => sessionStorage.getItem(DISMISSED) === "1");
  if (!user?.email_available || user.email_verified !== false || dismissed || pathname === "/verify-email") return null;
  return (
    <div className="mx-auto w-full max-w-6xl px-3 pt-2 sm:px-4">
      <div role="status" className="flex items-center gap-2 rounded-2xl border border-info/30 bg-info/10 py-1 pr-1 pl-4 text-[13px] text-ink">
        <EnvelopeSimple size={17} className="shrink-0 text-info" />
        <p className="min-w-0 flex-1 py-1.5">
          Your email is not verified. Our code may be in your spam folder.{" "}
          <Link to="/verify-email" className="font-semibold text-accent underline">
            Verify now
          </Link>
        </p>
        <button
          type="button"
          aria-label="Dismiss"
          onClick={() => {
            sessionStorage.setItem(DISMISSED, "1");
            setDismissed(true);
          }}
          className="press flex size-11 shrink-0 items-center justify-center rounded-xl text-muted hover:text-ink"
        >
          <X size={15} />
        </button>
      </div>
    </div>
  );
}
