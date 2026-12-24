/** "Delete my account", with what goes and a password before it happens. */

import { useMutation, useQuery } from "@tanstack/react-query";
import { Trash, Warning } from "@phosphor-icons/react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "./Toast";
import { Button, GlassCard, Input, SectionTitle } from "./ui";

interface Preview {
  needs_password: boolean;
  hosted_trips: { title: string; other_people: number }[];
}

export function DeleteAccount() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");

  const preview = useQuery({
    queryKey: ["delete-preview"],
    queryFn: () => api<Preview>("/api/v1/users/me/delete/"),
    enabled: open,
  });
  const remove = useMutation({
    mutationFn: () =>
      api("/api/v1/users/me/delete/", {
        method: "POST",
        body: preview.data?.needs_password ? { password: value } : { confirm: value },
      }),
    onSuccess: () => {
      // Leave the signed-in page first, or it would redirect to the sign-in screen.
      navigate("/", { replace: true });
      logout();
      toast.success("Your account has been deleted.");
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not delete the account."),
  });

  const data = preview.data;
  const ready = data && (data.needs_password ? value.length > 0 : value === "DELETE");

  return (
    <GlassCard className="mt-6">
      <SectionTitle icon={<Warning size={20} />}>Delete account</SectionTitle>
      <p className="text-sm text-ink-2">
        Removes your profile, chats, messages, memberships and the trips you host. This cannot be undone.
      </p>
      {!open ? (
        <Button variant="danger" className="mt-4" onClick={() => setOpen(true)}>
          <Trash size={16} /> Delete my account
        </Button>
      ) : !data ? (
        <p className="mt-4 text-sm text-muted">Checking what would be removed…</p>
      ) : (
        <form
          className="mt-4 flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (ready) remove.mutate();
          }}
        >
          {data.hosted_trips.length ? (
            <div className="rounded-2xl border border-line p-3 text-sm text-ink-2">
              <p className="font-semibold text-ink">These trips will be deleted for everyone on them:</p>
              <ul className="mt-1 list-disc pl-5">
                {data.hosted_trips.map((trip, index) => (
                  <li key={index}>
                    {trip.title}
                    {trip.other_people ? ` (${trip.other_people} other ${trip.other_people === 1 ? "person" : "people"})` : ""}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <p className="text-xs text-muted">
            Expenses you shared in other people's trips stay under "Deleted traveller", so their balances still add up.
          </p>
          <Input
            label={data.needs_password ? "Your password" : 'Type DELETE to confirm'}
            type={data.needs_password ? "password" : "text"}
            autoComplete={data.needs_password ? "current-password" : "off"}
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
          <div className="flex flex-wrap gap-3">
            <Button type="button" onClick={() => (setOpen(false), setValue(""))}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" disabled={!ready} busy={remove.isPending}>
              Delete forever
            </Button>
          </div>
        </form>
      )}
    </GlassCard>
  );
}
