/**
 * Platform feedback: floating button (always visible) that opens a dialog.
 * Anonymous-friendly — no login required. Posts to /api/v1/feedback/.
 */

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Bug, ChatCircleDots, PaperPlaneTilt, X } from "@phosphor-icons/react";

import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "./Toast";
import { Button, GlassCard, Input, Textarea } from "./ui";

async function postFeedback(payload: {
  name: string;
  email?: string;
  subject: string;
  content: string;
}) {
  return api<{ message: string; id: number }>("/api/v1/feedback/", {
    method: "POST",
    body: payload,
    auth: false,
  });
}

export function FeedbackButton() {
  const { user } = useAuth();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", email: "", subject: "", content: "" });
  const [sent, setSent] = useState(false);

  const submit = useMutation({
    mutationFn: () =>
      postFeedback({
        name: form.name.trim(),
        email: form.email.trim(),
        subject: form.subject.trim(),
        content: form.content.trim(),
      }),
    onSuccess: () => {
      setSent(true);
      toast.success("Feedback sent — thank you!");
      setTimeout(() => {
        setOpen(false);
        setSent(false);
        setForm({ name: "", email: "", subject: "", content: "" });
      }, 1800);
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Could not send feedback."),
  });

  const set = (key: keyof typeof form) => (
    event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>,
  ) => setForm((current) => ({ ...current, [key]: event.target.value }));

  return (
    <>
      {/* Floating button — raised above the workspace's mobile bottom nav */}
      <button
        type="button"
        aria-label="Send feedback"
        onClick={() => setOpen(true)}
        className="press fixed bottom-[calc(env(safe-area-inset-bottom)+84px)] right-4 z-40 flex items-center justify-center rounded-2xl border border-accent/30 bg-accent/20 text-accent backdrop-blur-xl hover:bg-accent/30 md:bottom-[calc(env(safe-area-inset-bottom)+20px)]"
        style={{ width: 52, height: 52 }}
      >
        <Bug size={22} />
      </button>

      {/* Dialog */}
      {open ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Send feedback"
          onClick={(event) => {
            if (event.target === event.currentTarget) setOpen(false);
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
        >
          <GlassCard className="rise w-full max-w-md">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="flex items-center gap-2 text-lg font-bold text-ink">
                  <ChatCircleDots size={20} className="text-accent" /> Send feedback
                </p>
                <p className="mt-0.5 text-sm text-muted">
                  Bug? Feature idea? Something broken? This goes straight to the TrailHunt team.
                </p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setOpen(false)}
                className="press rounded-lg p-1.5 text-muted hover:text-ink"
              >
                <X size={16} />
              </button>
            </div>

            {sent ? (
              <div className="mt-6 flex flex-col items-center gap-3 py-8 text-center">
                <span className="flex size-12 items-center justify-center rounded-full bg-on/15 text-2xl">
                  <PaperPlaneTilt size={24} className="text-on" />
                </span>
                <p className="font-semibold text-ink">Sent!</p>
                <p className="text-sm text-muted">Thanks for making TrailHunt better.</p>
              </div>
            ) : (
              <div className="mt-5 flex flex-col gap-3">
                <Input
                  label="Your name"
                  required
                  value={form.name}
                  onChange={set("name")}
                  placeholder={user?.profile.display_name || "Anonymous"}
                />
                <Input
                  label="Email (optional)"
                  type="email"
                  value={form.email}
                  onChange={set("email")}
                  placeholder={user?.email || "you@example.com"}
                />
                <Input
                  label="Subject"
                  required
                  value={form.subject}
                  onChange={set("subject")}
                  placeholder="Bug: cover image not loading / Feature: map view…"
                />
                <Textarea
                  label="What happened / what you want"
                  required
                  rows={4}
                  value={form.content}
                  onChange={set("content")}
                  placeholder="Tell us what's wrong or what would make this better…"
                />
                <Button
                  variant="primary"
                  full
                  busy={submit.isPending}
                  disabled={!form.name.trim() || !form.subject.trim() || !form.content.trim()}
                  onClick={() => submit.mutate()}
                  className="mt-2"
                >
                  <PaperPlaneTilt size={16} /> Send
                </Button>
              </div>
            )}
          </GlassCard>
        </div>
      ) : null}
    </>
  );
}
