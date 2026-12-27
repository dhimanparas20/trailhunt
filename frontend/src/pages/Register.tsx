/** Register: email + password with Google sign-in option. */

import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { EnvelopeSimple, Lock, Mountains } from "@phosphor-icons/react";

import { useAuth } from "../auth/AuthContext";
import { ApiError, fieldError } from "../api/client";
import { setDocumentMeta } from "../lib/seo";
import { Button, GlassCard, Input, Select } from "../components/ui";
import { GoogleButton } from "../components/GoogleButton";

function passwordStrength(password: string): { score: number; label: string } {
  let score = 0;
  if (password.length >= 8) score += 1;
  if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score += 1;
  if (/\d/.test(password)) score += 1;
  if (/[^A-Za-z0-9]/.test(password)) score += 1;
  const labels = ["Too short", "Weak", "Fair", "Good", "Strong"];
  return { score, label: labels[score] };
}

export function Register() {

  setDocumentMeta({
    title: "Create your account",
    description: "Join TrailHunt — host your own treks and trips or jump into someone else's plan.",
    path: "/register",
  });
  const { register } = useAuth();
  const navigate = useNavigate();
  // Carried between the sign-in pages, so an invite link still ends on its trip.
  const location = useLocation();
  const next = (location.state as { next?: string } | null)?.next ?? "/dashboard";
  const [form, setForm] = useState({
    display_name: "",
    email: "",
    password: "",
    password_confirm: "",
    gender: "",
    date_of_birth: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const strength = passwordStrength(form.password);

  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement>) =>
    setForm((current) => ({ ...current, [key]: event.target.value }));

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await register({
        email: form.email.trim(),
        password: form.password,
        password_confirm: form.password_confirm,
        display_name: form.display_name.trim(),
        date_of_birth: form.date_of_birth,
        ...(form.gender ? { gender: form.gender } : {}),
      });
      navigate(next, { replace: true });
    } catch (err) {
      setError(fieldError(err, "date_of_birth") ?? (err instanceof ApiError ? err.message : "Could not create the account."));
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
        <h1 className="mt-5 text-center text-[1.45rem] font-bold text-ink">Create your account</h1>
        <p className="mt-1 text-center text-sm text-muted">Join trips, pack lists and expense splits</p>

        <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
          <Input
            label="Display name"
            placeholder="How travellers will see you"
            value={form.display_name}
            onChange={set("display_name")}
          />
          <Input
            label="Date of birth"
            type="date"
            required
            autoComplete="bday"
            max={new Date().toISOString().slice(0, 10)}
            value={form.date_of_birth}
            onChange={set("date_of_birth")}
            hint="Others only see your age, and you can hide it later."
          />
          <Select
            label="Gender (optional)"
            value={form.gender}
            onChange={(event) => setForm((current) => ({ ...current, gender: event.target.value }))}
          >
            <option value="">Prefer not to say</option>
            <option value="MALE">Male</option>
            <option value="FEMALE">Female</option>
            <option value="OTHER">Other</option>
          </Select>
          <Input
            label="Email"
            type="email"
            required
            autoComplete="email"
            icon={<EnvelopeSimple size={16} />}
            placeholder="you@example.com"
            value={form.email}
            onChange={set("email")}
          />
          <Input
            label="Password"
            type="password"
            required
            autoComplete="new-password"
            icon={<Lock size={16} />}
            placeholder="At least 8 characters"
            value={form.password}
            onChange={set("password")}
          />
          {form.password ? (
            <div className="-mt-2 flex items-center gap-2">
              <div className="flex h-1.5 flex-1 gap-1">
                {[1, 2, 3, 4].map((slot) => (
                  <span
                    key={slot}
                    className={`h-full flex-1 rounded-full ${
                      slot <= strength.score
                        ? strength.score <= 1
                          ? "bg-danger"
                          : strength.score === 2
                            ? "bg-warn"
                            : strength.score === 3
                              ? "bg-info"
                              : "bg-on"
                        : "bg-glass-3"
                    }`}
                  />
                ))}
              </div>
              <span className="w-14 text-right text-xs text-muted">{strength.label}</span>
            </div>
          ) : null}
          <Input
            label="Confirm password"
            type="password"
            required
            autoComplete="new-password"
            icon={<Lock size={16} />}
            placeholder="Repeat the password"
            value={form.password_confirm}
            onChange={set("password_confirm")}
            error={
              form.password_confirm && form.password !== form.password_confirm
                ? "Passwords do not match"
                : undefined
            }
          />

          {error ? <p className="text-sm text-danger">{error}</p> : null}

          <Button type="submit" variant="primary" full busy={busy}>
            Create account
          </Button>
        </form>

        <GoogleButton next={next} />

        <p className="mt-6 border-t border-line pt-4 text-center text-sm text-ink-2">
          Already have an account?{" "}
          <Link to="/login" state={location.state} className="font-semibold text-accent hover:underline">
            Sign in
          </Link>
        </p>
      </GlassCard>
    </div>
  );
}
