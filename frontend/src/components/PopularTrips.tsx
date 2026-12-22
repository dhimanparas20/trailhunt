/**
 * "Hot this week": the top trips by visits and searches over the last 7 days,
 * as a podium. First place gets the big photo. Hidden while nothing ranks.
 */

import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Flame, MapPin } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { formatDateRange, formatMoney } from "../lib/format";
import { TrekCover } from "./TrekCard";
import { SectionHead } from "./ui";

const TOP = 3;

function PodiumCard({ trek, rank, className = "" }: { trek: api.TrekPublic; rank: number; className?: string }) {
  const first = rank === 1;
  return (
    <li className={className}>
      <Link
        to={`/treks/${trek.slug}`}
        className="group surface press hover-lift block h-full rounded-[1.75rem] p-2.5"
      >
        <article
          className={`relative isolate flex h-full flex-col justify-end overflow-hidden rounded-[1.25rem] ${
            first ? "min-h-80 lg:min-h-[27rem]" : "min-h-52"
          }`}
        >
          <div className="absolute inset-0 -z-10">
            <TrekCover trek={trek} />
            <div className="absolute inset-0 bg-gradient-to-t from-black/70 via-black/15 to-transparent" />
          </div>
          <span
            className={`btn-primary absolute top-3 left-3 flex items-center gap-1.5 rounded-xl font-display font-extrabold ${
              first ? "px-3.5 py-2 text-xl" : "px-3 py-1.5 text-base"
            }`}
          >
            {first ? <Flame size={20} weight="fill" aria-hidden="true" /> : null}
            <span className="sr-only">Number </span>
            {rank}
          </span>
          <div className="glass-photo m-2.5 rounded-2xl p-3.5 sm:p-4">
            <h3 className={`line-clamp-2 leading-tight font-bold ${first ? "text-xl sm:text-3xl" : "text-lg"}`}>
              {trek.title}
            </h3>
            <div className="mt-1.5 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm text-white/90">
              <span className="flex min-w-0 items-center gap-1.5">
                <MapPin size={14} weight="fill" className="shrink-0" aria-hidden="true" />
                <span className="truncate">{trek.location || formatDateRange(trek.start_date, trek.end_date)}</span>
              </span>
              {trek.cost_estimate ? (
                <span className="tabular font-semibold text-white">{formatMoney(trek.cost_estimate)}</span>
              ) : null}
            </div>
          </div>
        </article>
      </Link>
    </li>
  );
}

export function PopularTrips() {
  const { data } = useQuery({
    queryKey: ["public-treks", "popular"],
    queryFn: () => api.listPopularTreks(TOP),
  });
  const treks = data?.items ?? [];
  if (treks.length === 0) return null;

  // One trip fills the row; two split it; three make a podium.
  const span = (index: number) => {
    if (treks.length === 1) return "lg:col-span-5";
    if (index === 0) return "sm:col-span-2 lg:col-span-3 lg:row-span-2";
    return treks.length === 2 ? "sm:col-span-2 lg:col-span-2 lg:row-span-2" : "lg:col-span-2";
  };

  return (
    <section className="mx-auto w-full max-w-6xl px-4">
      <SectionHead title="Hot this week" note="The trips people visited and searched for most in the last 7 days." />
      <ol className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {treks.map((trek, index) => (
          <PodiumCard key={trek.slug} trek={trek} rank={index + 1} className={span(index)} />
        ))}
      </ol>
    </section>
  );
}
