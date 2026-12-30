/** Reset a forgotten password: ask for a code, then set the new password. */

import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";

import * as accountApi from "../api/account";
import { ApiError, fieldError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { CodeInput, useCooldown } from "../components/CodeEmail";
import { SpamNote } from "../components/SpamNote";
import { useToast } from "../components/Toast";
import { Button, GlassCard, Input } from "../components/ui";
import { setDocumentMeta } from "../lib/seo";

/** A field's own message is shown under the field; anything else above the button. */
function formError(error: unknown, fields: string[]) {
  if (!error || fields.some((field) => fieldError(error, field))) return "";
  return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
}

export function ForgotPassword() {
  setDocumentMeta({
    title: "Reset password",
    description: "Reset your TrailHunt password with a code sent to your email.",
    path: "/forgot-password",
    noindex: true,
  });
  const navigate = useNavigate();
  const { state } = useLocation();
  const toast = useToast();
  const { logout } = useAuth();
  const [step, setStep] = useState<"email" | "code">("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [wait, startWait] = useCooldown();

  const ask = useMutation({
    mutationFn: () => accountApi.requestPasswordReset(email.trim()),
    onSuccess: (result) => {
      startWait(result.retry_after);
      setStep("code");
      toast.success(result.message);
    },
  });

  const confirm = useMutation({
    mutationFn: () =>
      accountApi.confirmPasswordReset({
        email: email.trim(),
        code,
        new_password: password,
        new_password_confirm: again,
      }),
    onSuccess: (result) => {
      logout();
      toast.success(result.message);
      navigate("/login", { replace: true, state });
    },
  });

  const otherError = step === "email" ? formError(ask.error, ["email"]) : formError(confirm.error, ["code", "new_password", "new_password_confirm"]) || formError(ask.error, []);

  return (
    <div className="flex min-h-[70vh] items-center justify-center py-8">
      <GlassCard className="rise w-full max-w-sm sm:p-8">
        <h1 className="text-center text-[1.45rem] font-bold text-ink">Reset your password</h1>
        <p className="mt-1 text-center text-sm break-words text-muted">
          {step === "email" ? "We email you a code to set a new one." : `If ${email.trim()} has an account, we sent it a code.`}
        </p>

        {step === "email" ? (
          <form
            className="mt-6 flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              ask.mutate();
            }}
          >
            <Input
              label="Email"
              type="email"
              required
              autoComplete="email"
              placeholder="you@example.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              error={fieldError(ask.error, "email")}
            />
            {otherError ? <p role="alert" className="text-sm text-danger">{otherError}</p> : null}
            <Button type="submit" variant="primary" full busy={ask.isPending}>
              Email me a code
            </Button>
          </form>
        ) : (
          <form
            className="mt-6 flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              confirm.mutate();
            }}
          >
            <SpamNote what="the code" />
            <CodeInput value={code} onChange={(event) => setCode(event.target.value)} error={fieldError(confirm.error, "code")} />
            <Input
              label="New password"
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              error={fieldError(confirm.error, "new_password")}
            />
            <Input
              label="New password again"
              type="password"
              required
              autoComplete="new-password"
              value={again}
              onChange={(event) => setAgain(event.target.value)}
              error={fieldError(confirm.error, "new_password_confirm")}
            />
            {otherError ? <p role="alert" className="text-sm text-danger">{otherError}</p> : null}
            <Button type="submit" variant="primary" full busy={confirm.isPending}>
              Set new password
            </Button>
            <div className="flex flex-wrap justify-between gap-2">
              <Button variant="ghost" className="px-2" onClick={() => setStep("email")}>
                Change email
              </Button>
              <Button variant="ghost" className="px-2" disabled={wait > 0} busy={ask.isPending} onClick={() => ask.mutate()}>
                {wait > 0 ? `Resend in ${wait}s` : "Resend code"}
              </Button>
            </div>
          </form>
        )}

        <p className="mt-6 border-t border-line pt-4 text-center text-sm">
          <Link to="/login" state={state} className="font-semibold text-accent hover:underline">
            Back to sign in
          </Link>
        </p>
      </GlassCard>
    </div>
  );
}
