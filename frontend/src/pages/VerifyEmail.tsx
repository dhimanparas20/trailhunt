/** Prove the account's email with a code. Optional: nothing is blocked. */

import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { CheckCircle } from "@phosphor-icons/react";

import * as accountApi from "../api/account";
import { ApiError, fieldError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { CodeInput, useCooldown } from "../components/CodeEmail";
import { SpamNote } from "../components/SpamNote";
import { useToast } from "../components/Toast";
import { Button, GlassCard } from "../components/ui";
import { setDocumentMeta } from "../lib/seo";

export function VerifyEmail() {
  setDocumentMeta({ title: "Verify email", description: "Verify your TrailHunt email address.", path: "/verify-email", noindex: true });
  const { user, refreshUser } = useAuth();
  const toast = useToast();
  const [code, setCode] = useState("");
  const [wait, startWait] = useCooldown();

  const send = useMutation({
    mutationFn: accountApi.sendVerificationCode,
    onSuccess: async (result) => {
      toast.success(result.message);
      if (result.email_verified) await refreshUser();
      else startWait(result.retry_after);
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not send the code."),
  });

  const verify = useMutation({
    mutationFn: () => accountApi.verifyEmail(code),
    onSuccess: async (result) => {
      await refreshUser();
      toast.success(result.message);
    },
    onError: (error) => {
      if (!fieldError(error, "code")) toast.error(error instanceof ApiError ? error.message : "Could not verify.");
    },
  });

  if (!user) return null;

  return (
    <div className="flex min-h-[60vh] items-center justify-center py-8">
      <GlassCard className="rise w-full max-w-sm sm:p-8">
        <h1 className="text-center text-[1.45rem] font-bold text-ink">Verify your email</h1>
        <p className="mt-1 text-center text-sm break-words text-muted">{user.email}</p>

        {user.email_verified ? (
          <p className="mt-6 flex items-center justify-center gap-2 font-semibold text-on">
            <CheckCircle size={20} weight="fill" /> Verified
          </p>
        ) : !user.email_available ? (
          <p className="mt-6 text-center text-sm text-ink-2">Email is not available on this server right now.</p>
        ) : (
          <form
            className="mt-6 flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              verify.mutate();
            }}
          >
            <p className="text-sm text-ink-2">
              Verified accounts can get email alerts and trip reminders. Enter the code we emailed you, or ask for a new one.
            </p>
            <SpamNote what="the code" />
            <CodeInput value={code} onChange={(event) => setCode(event.target.value)} error={fieldError(verify.error, "code")} />
            <Button type="submit" variant="primary" full busy={verify.isPending}>
              Verify
            </Button>
            <Button full disabled={wait > 0} busy={send.isPending} onClick={() => send.mutate()}>
              {wait > 0 ? `Send again in ${wait}s` : "Send me a code"}
            </Button>
          </form>
        )}

        <p className="mt-6 border-t border-line pt-4 text-center text-sm">
          <Link to="/profile?tab=notifications" className="font-semibold text-accent hover:underline">
            Notification settings
          </Link>
        </p>
      </GlassCard>
    </div>
  );
}
