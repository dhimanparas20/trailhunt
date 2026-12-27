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

let loading: Promise<GoogleAccounts> | null = null;

/** Google's script, loaded once however often the sign-in pages open. */
function loadGoogle(): Promise<GoogleAccounts> {
  loading ??= new Promise<GoogleAccounts>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => {
      const google = (window as { google?: GoogleAccounts }).google;
      if (google) resolve(google);
      else reject(new Error("Google sign-in did not load"));
    };
    script.onerror = () => {
      script.remove();
      loading = null; // The next visit tries again.
      reject(new Error("Google sign-in did not load"));
    };
    document.head.appendChild(script);
  });
  return loading;
}

export function GoogleButton({ next = "/dashboard" }: { next?: string }) {
  const { loginWithGoogle } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const buttonRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);

  const signIn = useRef(async (_credential: string) => {});
  useEffect(() => {
    signIn.current = async (credential) => {
      try {
        await loginWithGoogle(credential);
        navigate(next, { replace: true });
      } catch (err) {
        const message = err instanceof ApiError ? err.message : "Google sign-in failed.";
        setError(message);
        toast.error(message);
      }
    };
  });

  // Once per mount: rendering the button again would close an open sign-in.
  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return;
    let gone = false;
    loadGoogle().then(
      (google) => {
        if (gone || !buttonRef.current) return;
        google.accounts.id.initialize({
          client_id: GOOGLE_CLIENT_ID,
          callback: (response) => void signIn.current(response.credential),
        });
        google.accounts.id.renderButton(buttonRef.current, {
          theme: "filled_black",
          size: "large",
          shape: "pill",
          text: "continue_with",
          logo_alignment: "center",
          // Google draws a fixed width: fit the card on narrow phones.
          width: Math.max(200, Math.min(320, (buttonRef.current.parentElement?.clientWidth ?? 320) - 10)),
        });
        setReady(true);
      },
      () => {},
    );
    return () => {
      gone = true;
    };
  }, []);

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
        <div ref={buttonRef} />
      </div>
      {error ? <p className="text-sm text-danger">{error}</p> : null}
    </div>
  );
}
