/** /join/:code — join via a shared code (requires sign-in). One click, unless
    the host requires details first: then the missing ones are asked here.
    Someone a host removed asks to come back instead. */

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { CheckCircle, Clock, Mountains, Prohibit } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { useAuth } from "../auth/AuthContext";
import { JoinDetailsFields, PersonalConsent, SafetyConsent, useJoinDetails } from "../components/JoinDetails";
import { useToast } from "../components/Toast";
import { ApiError } from "../api/client";
import { GENDER_POLICY_LABELS } from "../lib/format";
import { Button, GlassCard, Spinner, Textarea } from "../components/ui";

export function JoinLanding() {
  const { code = "" } = useParams();
  const { user, ready } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [message, setMessage] = useState("");
  const [shareHealth, setShareHealth] = useState(false);
  const [sharePersonal, setSharePersonal] = useState(false);
  const details = useJoinDetails({ code }, ready);
  const { requirements } = details;
  const asks = Boolean(
    requirements &&
      !requirements.already_member &&
      (requirements.removed ||
        requirements.gender_policy !== "ANY" ||
        requirements.require_health_info || requirements.require_personal_info),
  );
  const removed = Boolean(asks && requirements?.removed);

  const join = useMutation({
    mutationFn: async () => {
      if (asks) await details.save();
      const consent = { shareHealth, sharePersonal };
      if (!removed) return api.joinViaCode(code, consent);
      await api.requestRejoin(code, message.trim(), consent);
      return null;
    },
    onSuccess: (result) => {
      if (!result) {
        toast.success("Request sent. The host will review it.");
        void queryClient.invalidateQueries({ queryKey: ["my-join-requests"] });
        void details.refetch();
        return;
      }
      if (result.joined) toast.success("You're in! Welcome to the trip.");
      navigate(`/trek/${result.trek.slug}`, { replace: true });
    },
    onError: (error) => {
      toast.error(error instanceof ApiError ? error.message : "Join failed. Check your connection.");
      // With a form on screen, stay: nothing typed is lost.
      if (asks) void details.refetch();
      else navigate("/dashboard", { replace: true });
    },
  });

  // Nothing to ask: join straight away, once.
  const started = useRef(false);
  useEffect(() => {
    if (!requirements || asks || started.current) return;
    started.current = true;
    join.mutate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requirements, asks]);

  const { failed } = details;
  useEffect(() => {
    if (!failed) return;
    const unknown = failed instanceof ApiError && failed.status === 404;
    toast.error(
      unknown ? "No trip found for this join code." : failed instanceof ApiError ? failed.message : "Join failed. Check your connection.",
    );
    navigate("/dashboard", { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [failed]);

  if (asks && requirements?.gender_blocked) {
    return (
      <div className="flex min-h-[70vh] items-center justify-center py-6">
        <GlassCard className="rise w-full max-w-md text-center">
          <Prohibit size={36} className="mx-auto text-warn" />
          <h1 className="mt-3 text-xl font-bold break-words text-ink">
            {requirements.trek_title} is {GENDER_POLICY_LABELS[requirements.gender_policy].toLowerCase()}
          </h1>
          <p className="mt-2 text-sm text-ink-2">
            You can't join it with the gender on your profile. If that's wrong, you can change it in your profile.
          </p>
          <div className="mt-5 flex gap-3">
            <Button full onClick={() => navigate("/profile")}>
              Open profile
            </Button>
            <Button variant="primary" full onClick={() => navigate("/treks", { replace: true })}>
              Browse trips
            </Button>
          </div>
        </GlassCard>
      </div>
    );
  }

  if (removed && requirements?.request_open) {
    return (
      <div className="flex min-h-[70vh] items-center justify-center py-6">
        <GlassCard className="rise w-full max-w-md text-center">
          <Clock size={36} className="mx-auto text-accent" />
          <h1 className="mt-3 text-xl font-bold text-ink">Waiting for the host</h1>
          <p className="mt-2 text-sm text-ink-2">
            Your request to rejoin {requirements.trek_title} is with the host. You'll be back on the trip once they
            approve it.
          </p>
          <Button variant="primary" full className="mt-5" onClick={() => navigate("/dashboard", { replace: true })}>
            Go to My trips
          </Button>
        </GlassCard>
      </div>
    );
  }

  if (asks && requirements) {
    return (
      <div className="flex min-h-[70vh] items-center justify-center py-6">
        <GlassCard className="rise w-full max-w-md">
          {removed ? (
            <>
              <h1 className="flex items-start gap-2 text-xl font-bold text-ink">
                <Prohibit size={24} className="mt-0.5 shrink-0 text-danger" />
                <span className="min-w-0 break-words">You were removed from {requirements.trek_title}</span>
              </h1>
              <p className="mt-2 text-sm text-ink-2">
                A host took you off this trip, so the invite link no longer works for you. You can rejoin once a host
                approves your request.
              </p>
            </>
          ) : (
            <>
              <h1 className="text-xl font-bold text-ink">Join {requirements.trek_title}</h1>
              <p className="mt-1 text-sm text-ink-2">
                {requirements.gender_policy !== "ANY"
                  ? `This trip is ${GENDER_POLICY_LABELS[requirements.gender_policy].toLowerCase()}. `
                  : ""}
                {requirements.missing.length > 0 || requirements.require_health_info || requirements.require_personal_info
                  ? `${requirements.host_name} asks for a few details before anyone joins.`
                  : `Hosted by ${requirements.host_name}.`}
              </p>
            </>
          )}
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (!join.isPending) join.mutate();
            }}
          >
            {removed ? (
              <Textarea
                rows={3}
                label="Message to the host"
                placeholder="Optional"
                maxLength={2000}
                value={message}
                onChange={(event) => setMessage(event.target.value)}
                className="mt-4"
              />
            ) : null}
            {requirements.require_personal_info ? (
              <PersonalConsent checked={sharePersonal} onChange={setSharePersonal} />
            ) : null}
            {requirements.require_health_info ? (
              <SafetyConsent required checked={shareHealth} onChange={setShareHealth} />
            ) : null}
            <JoinDetailsFields {...details.fields} />
            <div className="mt-5 flex gap-3">
              <Button type="button" full onClick={() => navigate("/dashboard", { replace: true })}>
                Not now
              </Button>
              <Button
                type="submit"
                full
                variant="primary"
                busy={join.isPending}
                disabled={
                  !details.ready ||
                  (requirements.require_health_info && !shareHealth) ||
                  (requirements.require_personal_info && !sharePersonal)
                }
              >
                {removed ? "Ask to rejoin" : "Join trip"}
              </Button>
            </div>
          </form>
        </GlassCard>
      </div>
    );
  }

  return (
    <div className="flex min-h-[70vh] items-center justify-center">
      <GlassCard className="rise w-full max-w-sm p-8 text-center">
        <div className="mx-auto flex size-16 items-center justify-center rounded-2xl bg-linear-to-b from-accent to-accent-strong shadow-[0_8px_28px_rgb(13_148_136/0.25)]">
          {user ? <Spinner /> : <Mountains size={30} weight="fill" className="text-on-accent" />}
        </div>
        {!user && ready ? (
          <>
            <h1 className="mt-5 text-xl font-bold text-ink">Almost there</h1>
            <p className="mt-2 text-sm text-ink-2">Sign in to join the trip with code</p>
            <p className="mt-2 font-mono text-lg tracking-[0.2em] text-accent">{code}</p>
            <Button variant="primary" full className="mt-5" onClick={() => navigate("/login", { state: { next: `/join/${code}` } })}>
              Sign in to join
            </Button>
          </>
        ) : (
          <>
            <h1 className="mt-5 text-xl font-bold text-ink">Joining…</h1>
            <p className="mt-2 flex items-center justify-center gap-1.5 text-sm text-ink-2">
              <CheckCircle size={15} className="text-on" /> Hang on while we add you to the trip.
            </p>
          </>
        )}
      </GlassCard>
    </div>
  );
}
