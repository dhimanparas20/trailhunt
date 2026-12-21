/** /join/:code — one-click join via a shared code (requires sign-in). */

import { useMutation } from "@tanstack/react-query";
import { useEffect } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { CheckCircle, Mountains } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import { ApiError } from "../api/client";
import { Button, GlassCard, Spinner } from "../components/ui";

export function JoinLanding() {
  const { code = "" } = useParams();
  const { user, ready } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();

  const join = useMutation({
    mutationFn: () => api.joinViaCode(code),
    onSuccess: (result) => {
      if (result.joined) toast.success("You're in! Welcome to the trek.");
      navigate(`/trek/${result.trek.slug}`, { replace: true });
    },
    onError: (error) => {
      toast.error(error instanceof ApiError ? error.message : "Join failed.");
      navigate("/dashboard", { replace: true });
    },
  });

  useEffect(() => {
    if (ready && user && !join.isPending) {
      join.mutate();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, user]);

  return (
    <div className="flex min-h-[70vh] items-center justify-center">
      <GlassCard className="rise w-full max-w-sm p-8 text-center">
        <div className="mx-auto flex size-16 items-center justify-center rounded-2xl bg-linear-to-b from-accent to-accent-strong shadow-[0_8px_28px_rgb(13_148_136/0.25)]">
          {join.isPending ? <Spinner /> : <Mountains size={30} weight="fill" className="text-[#04120f]" />}
        </div>
        {!user && ready ? (
          <>
            <h1 className="mt-5 text-xl font-bold text-ink">Almost there</h1>
            <p className="mt-2 text-sm text-ink-2">Sign in to join the trek with code</p>
            <p className="mt-2 font-mono text-lg tracking-[0.2em] text-accent">{code}</p>
            <Button variant="primary" full className="mt-5" onClick={() => navigate("/login", { state: { next: `/join/${code}` } })}>
              Sign in to join
            </Button>
          </>
        ) : (
          <>
            <h1 className="mt-5 text-xl font-bold text-ink">Joining…</h1>
            <p className="mt-2 flex items-center justify-center gap-1.5 text-sm text-ink-2">
              <CheckCircle size={15} className="text-on" /> Hang on while we add you to the trek.
            </p>
          </>
        )}
      </GlassCard>
    </div>
  );
}
