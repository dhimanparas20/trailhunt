/** Members: the crew — display identity only (no emails, ever). */

import { useQuery } from "@tanstack/react-query";
import { Crown, Users } from "@phosphor-icons/react";

import * as api from "../../api/auth";
import { formatDate } from "../../lib/format";
import { useWorkspace } from "./TrekWorkspace";
import { Avatar, Badge, EmptyState, GlassCard, Skeleton } from "../../components/ui";
import { Link } from "react-router-dom";

export function MembersPage() {
  const { slug } = useWorkspace();

  const { data, isLoading } = useQuery({
    queryKey: ["members", slug],
    queryFn: () => api.listMembers(slug),
  });

  if (isLoading) {
    return (
      <div className="grid gap-3 sm:grid-cols-2">
        {[0, 1, 2, 3].map((key) => (
          <Skeleton key={key} className="h-24" />
        ))}
      </div>
    );
  }
  if (!data) return null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2 text-sm text-muted">
        <Users size={16} /> {data.total} {data.total === 1 ? "participant" : "participants"}
      </div>

      {data.items.length === 0 ? (
        <EmptyState title="No members yet" />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {data.items.map((member) => (
            <GlassCard key={member.user_id} className="flex items-start gap-3">
              <Avatar name={member.display_name} url={member.avatar_url} size={46} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <p className="truncate font-semibold text-ink">{member.display_name}</p>
                  {member.role === "HOST" ? (
                    <Link to={`/host/${member.user_id}`}>
                      <Badge tone="accent">
                        <Crown size={11} weight="fill" /> Host · reviews
                      </Badge>
                    </Link>
                  ) : null}
                </div>
                {member.bio ? <p className="mt-1 line-clamp-2 text-sm text-ink-2">{member.bio}</p> : null}
                <p className="mt-1.5 text-xs text-muted">Joined {formatDate(member.joined_at)}</p>
              </div>
            </GlassCard>
          ))}
        </div>
      )}

      {data.pages > 1 ? <p className="text-center text-xs text-muted">Showing page {data.page} of {data.pages}</p> : null}
    </div>
  );
}
