/** Login: email + password (JWT) with an optional Google button (GIS). */

import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { EnvelopeSimple, Eye, EyeSlash, Lock, Mountains } from "@phosphor-icons/react";

import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import { Button, GlassCard, Input } from "../components/ui";

const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID as string | undefined;

export function Login() {
  const { login, loginWithGoogle } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const googleButtonRef = useRef<HTMLDivElement>(null);

  const next = (location.state as { next?: string } | null)?.next ?? "/dashboard";

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await login(email.trim(), password);
      navigate(next, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign in failed. Try again.");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return;
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => {
      const google = (window as { google?: { accounts: { id: { initialize: (o: object) => void; renderButton: (el: HTMLElement, o: object) => void } } } }).google;
      if (!google || !googleButtonRef.current) return;
      google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: async (response: { credential: string }) => {
          try {
            await loginWithGoogle(response.credential);
            navigate(next, { replace: true });
          } catch (err) {
            setError(err instanceof ApiError ? err.message : "Google sign-in failed.");
          }
        },
      });
      google.accounts.id.renderButton(googleButtonRef.current, {
        theme: "filled_black",
        size: "large",
        shape: "pill",
        text: "continue_with",
        width: 320,
      });
    };
    document.head.appendChild(script);
    return () => {
      script.remove();
    };
  }, [loginWithGoogle, navigate, next]);

  return (
    <div className="flex min-h-[70vh] items-center justify-center">
      <GlassCard className="rise w-full max-w-sm p-8">
        <div className="mx-auto flex size-16 items-center justify-center rounded-2xl bg-linear-to-b from-accent to-accent-strong shadow-[0_8px_28px_rgb(13_148_136/0.25)]">
          <Mountains size={30} weight="fill" className="text-[#04120f]" />
        </div>
        <h1 className="mt-5 text-center text-[1.45rem] font-bold text-ink">Welcome back</h1>
        <p className="mt-1 text-center text-sm text-muted">Sign in to your participant account</p>

        <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
          <Input
            label="Email"
            type="email"
            required
            autoComplete="email"
            icon={<EnvelopeSimple size={16} />}
            placeholder="you@example.com"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <label className="block">
            <span className="mb-1.5 block text-[12.5px] font-semibold text-ink-2">Password</span>
            <span className="relative block">
              <Lock size={16} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted" />
              <input
                type={showPassword ? "text" : "password"}
                required
                autoComplete="current-password"
                placeholder="••••••••"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="w-full rounded-xl border border-line bg-glass-2 py-3 pr-12 pl-11 text-[15px] text-ink placeholder:text-muted focus:border-accent focus:outline-none focus:ring-3 focus:ring-accent/20"
              />
              <button
                type="button"
                aria-label={showPassword ? "Hide password" : "Show password"}
                onClick={() => setShowPassword((current) => !current)}
                className="press absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-muted hover:text-ink"
              >
                {showPassword ? <EyeSlash size={16} /> : <Eye size={16} />}
              </button>
            </span>
          </label>

          {error ? <p className="text-sm text-danger">{error}</p> : null}

          <Button type="submit" variant="primary" full busy={busy}>
            Sign in
          </Button>
        </form>

        {GOOGLE_CLIENT_ID ? (
          <div className="mt-5 flex flex-col items-center gap-2">
            <div className="flex w-full items-center gap-3 text-[11px] tracking-wide text-muted uppercase">
              <span className="h-px flex-1 bg-line" /> or <span className="h-px flex-1 bg-line" />
            </div>
            <div ref={googleButtonRef} />
          </div>
        ) : null}

        <p className="mt-6 border-t border-line pt-4 text-center text-sm text-ink-2">
          New here?{" "}
          <Link to="/register" className="font-semibold text-accent hover:underline">
            Create an account
          </Link>
        </p>
      </GlassCard>
    </div>
  );
}
