/**
 * Google sign-in button — reusable for both Login and Register.
 * Uses Google Identity Services (GIS) rendered in a themed container.
 */

import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { useToast } from "./Toast";
import { ApiError } from "../api/client";

const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID as string | undefined;

interface GoogleAccounts {
  accounts: {
    id: {
      initialize: (config: {
        client_id: string;
        callback: (response: { credential: string }) => void;
      }) => void;
      renderButton: (
        element: HTMLElement,
        options: {
          theme?: string;
          size?: string;
          shape?: string;
          text?: string;
          width?: number;
          logo_alignment?: string;
        },
      ) => void;
    };
  };
}

export function GoogleButton({ next = "/dashboard" }: { next?: string }) {
  const { loginWithGoogle } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const buttonRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return;

    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;

    script.onload = () => {
      const google = (window as { google?: GoogleAccounts }).google;
      if (!google || !buttonRef.current) return;

      google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: async (response: { credential: string }) => {
          try {
            await loginWithGoogle(response.credential);
            navigate(next, { replace: true });
          } catch (err) {
            setError(err instanceof ApiError ? err.message : "Google sign-in failed.");
            toast.error(err instanceof ApiError ? err.message : "Google sign-in failed.");
          }
        },
      });

      google.accounts.id.renderButton(buttonRef.current, {
        theme: "filled_black",
        size: "large",
        shape: "pill",
        text: "continue_with",
        logo_alignment: "center",
        width: 320,
      });
      setReady(true);
    };

    document.head.appendChild(script);
    return () => {
      script.remove();
    };
  }, [loginWithGoogle, navigate, next, toast]);

  if (!GOOGLE_CLIENT_ID) return null;

  return (
    <div className="mt-5 flex flex-col items-center gap-3">
      {/* Divider */}
      <div className="flex w-full items-center gap-3 text-[11px] font-semibold tracking-wide text-muted uppercase">
        <span className="h-px flex-1 bg-line" /> or continue with <span className="h-px flex-1 bg-line" />
      </div>
      {/* Google button in a themed container */}
      <div
        className="glass flex w-full items-center justify-center rounded-full border border-line px-1 py-1"
        style={{ opacity: ready ? 1 : 0, transition: "opacity 300ms" }}
      >
        <div ref={buttonRef} className="scale-[0.92] sm:scale-100" />
      </div>
      {error ? <p className="text-sm text-danger">{error}</p> : null}
    </div>
  );
}
