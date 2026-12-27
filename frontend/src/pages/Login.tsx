/** Login: email + password + Google sign-in. */

import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { EnvelopeSimple, Eye, EyeSlash, Lock, Mountains } from "@phosphor-icons/react";

import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import { setDocumentMeta } from "../lib/seo";
import { Button, GlassCard, Input } from "../components/ui";
import { GoogleButton } from "../components/GoogleButton";

export function Login() {

  setDocumentMeta({
    title: "Sign in",
    description: "Sign in to TrailHunt to join trips, pack from shared checklists and split expenses with your crew.",
    path: "/login",
  });
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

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

  return (
    <div className="flex min-h-[70vh] items-center justify-center py-8">
      <GlassCard className="rise w-full max-w-sm p-8">
        <div className="mx-auto flex size-16 items-center justify-center rounded-2xl bg-linear-to-b from-accent to-accent-strong shadow-[0_8px_28px_rgb(13_148_136/0.25)]">
          <Mountains size={30} weight="fill" className="text-on-accent" />
        </div>
        <h1 className="mt-5 text-center text-[1.45rem] font-bold text-ink">Welcome back</h1>
        <p className="mt-1 text-center text-sm text-muted">Sign in to your traveller account</p>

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
                className="w-full rounded-2xl border border-line bg-glass-2 py-3 pr-12 pl-11 text-[15px] text-ink placeholder:text-muted focus:border-accent focus:outline-none focus:ring-3 focus:ring-accent/20"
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

          <Link to="/forgot-password" state={location.state} className="-mt-2 flex min-h-11 items-center self-end text-sm font-semibold text-accent hover:underline">
            Forgot password?
          </Link>

          {error ? <p className="text-sm text-danger">{error}</p> : null}

          <Button type="submit" variant="primary" full busy={busy}>
            Sign in
          </Button>
        </form>

        <GoogleButton next={next} />

        <p className="mt-6 border-t border-line pt-4 text-center text-sm text-ink-2">
          New here?{" "}
          <Link to="/register" state={location.state} className="font-semibold text-accent hover:underline">
            Create an account
          </Link>
        </p>
      </GlassCard>
    </div>
  );
}
