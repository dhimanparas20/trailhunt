/**
 * TrekCard: a neumorphic tray holding the trip photo, with glass chips
 * floating on the image. Used by the landing, browse and host pages.
 */

import type { KeyboardEvent, MouseEvent, ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { MapPin, Star, Users } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { formatDateRange, formatMoney } from "../lib/format";
import { RIDGES } from "../lib/ridges";
import { GenderCounts, GenderPolicyBadge } from "./people";
import { Avatar, Badge, STATUS_TONES } from "./ui";

/** Photo, or a drawn ridgeline when the host has not added one. */
export function TrekCover({ trek, className = "" }: { trek: api.TrekPublic; className?: string }) {
  if (trek.cover_image_url) {
    return (
      <img
        src={trek.cover_thumbnail_url ?? trek.cover_image_url}
        alt=""
        loading="lazy"
        className={`size-full object-cover transition-transform duration-700 ease-[var(--ease-soft)] group-hover:scale-[1.05] ${className}`}
      />
    );
  }
  return (
    <div aria-hidden="true" className={`relative size-full ${className}`} style={{ background: "var(--hero-sky)" }}>
      <svg viewBox="0 0 1600 600" preserveAspectRatio="xMidYMax slice" className="absolute inset-x-0 bottom-0 h-[85%] w-full">
        {[0, 2, 3].map((layer) => (
          <path key={layer} d={RIDGES[layer]} fill={`var(--hero-ridge-${layer + 1})`} />
        ))}
      </svg>
    </div>
  );
}

function PhotoChip({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <span className={`glass-photo inline-flex items-center gap-1.5 rounded-xl px-2.5 py-1.5 text-xs font-semibold ${className}`}>
      {children}
    </span>
  );
}

export function TrekCard({ trek, fromSearch = false }: {
  trek: api.TrekPublic;
  /** Set on search results: opening one counts towards the popular ranking. */
  fromSearch?: boolean;
}) {
  const navigate = useNavigate();
  // The host name is a span[role=link], NOT a <Link>: an <a> inside the card's
  // outer <a> is invalid HTML. Keyboard support keeps it accessible.
  const openHost = (event: MouseEvent | KeyboardEvent) => {
    event.preventDefault();
    event.stopPropagation();
    navigate(`/host/${trek.host_id}`);
  };
  const kind = trek.kind === "TREK" ? `${trek.difficulty.toLowerCase()} trek` : trek.trip_type || "Trip";

  return (
    <Link to={`/treks/${trek.slug}`} state={fromSearch ? { fromSearch } : undefined} className="group block h-full rounded-[1.75rem]">
      <article className="surface press hover-lift flex h-full flex-col rounded-[1.75rem] p-2.5">
        <div className="relative aspect-[16/11] overflow-hidden rounded-[1.25rem]">
          <TrekCover trek={trek} />
          <div className="absolute inset-x-2.5 top-2.5 flex items-start justify-between gap-2">
            <PhotoChip>
              <span className="first-letter:uppercase">{kind}</span>
            </PhotoChip>
            {trek.avg_rating ? (
              <PhotoChip>
                <Star size={13} weight="fill" className="text-[#fcd34d]" /> {trek.avg_rating} ({trek.review_count})
              </PhotoChip>
            ) : null}
          </div>
          <PhotoChip className="absolute bottom-2.5 left-2.5">{formatDateRange(trek.start_date, trek.end_date)}</PhotoChip>
        </div>

        <div className="flex flex-1 flex-col px-2.5 pt-4 pb-2">
          <h3 className="line-clamp-2 text-[1.2rem] leading-snug font-bold tracking-tight text-ink transition-colors group-hover:text-accent">
            {trek.title}
          </h3>
          <p className="mt-1.5 flex items-center gap-1.5 text-sm text-ink-2">
            <MapPin size={15} weight="fill" className="shrink-0 text-accent" />
            <span className="truncate">{trek.location || "Location to be announced"}</span>
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>
              <span className="lowercase first-letter:uppercase">{trek.status}</span>
            </Badge>
            {trek.spots_left !== null ? (
              <Badge tone={trek.spots_left === 0 ? "danger" : trek.spots_left <= 3 ? "warn" : "muted"}>
                <Users size={13} /> {trek.spots_left === 0 ? "Full" : `${trek.spots_left} ${trek.spots_left === 1 ? "spot" : "spots"} left`}
              </Badge>
            ) : null}
            <GenderPolicyBadge policy={trek.gender_policy} />
            <GenderCounts counts={trek.gender_counts} className="sm:ml-auto" />
          </div>
          <div className="mt-auto flex items-end justify-between gap-3 pt-5">
            <span
              role="link"
              tabIndex={0}
              aria-label={`Host profile: ${trek.host_name}`}
              onClick={openHost}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") openHost(event);
              }}
              className="flex min-w-0 items-center gap-2 rounded-lg text-[13px] text-ink-2 hover:text-accent"
            >
              <Avatar name={trek.host_name} url={trek.host_avatar} size={30} />
              <span className="truncate">{trek.host_name}</span>
            </span>
            {trek.cost_estimate ? (
              <span className="tabular shrink-0 text-right font-display text-lg leading-none font-bold text-ink">
                {formatMoney(trek.cost_estimate, trek.currency)}
                <span className="mt-1 block font-sans text-xs font-medium text-muted">per person</span>
              </span>
            ) : null}
          </div>
        </div>
      </article>
    </Link>
  );
}
