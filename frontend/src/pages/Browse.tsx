/** Browse public treks: filters, search and sort live in the query string. */

import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { MagnifyingGlass, SlidersHorizontal } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { TrekCard } from "./Landing";
import { EmptyState, Input, Pagination, Select, Skeleton } from "../components/ui";

const DEFAULT_SORT = "start_date";

export function Browse() {
  const [params, setParams] = useSearchParams();

  const q = params.get("q") ?? "";
  const difficulty = params.get("difficulty") ?? "";
  const status = params.get("status") ?? "";
  const sort = params.get("sort") ?? DEFAULT_SORT;
  const page = Number(params.get("page") ?? "1");

  const { data, isLoading } = useQuery({
    queryKey: ["public-treks", q, difficulty, status, sort, page],
    queryFn: () => api.listPublicTreks({ q, difficulty, status, sort, page }),
  });

  const update = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(patch)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    if (!("page" in patch)) next.delete("page");
    setParams(next, { replace: true });
  };

  return (
    <div className="flex flex-col gap-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight text-ink">Browse treks</h1>
        <p className="mt-1 text-sm text-ink-2">Publicly listed treks from the community. Join links open more.</p>
      </header>

      <form
        className="glass flex flex-col gap-3 rounded-2xl border border-line p-4 sm:flex-row sm:items-end"
        onSubmit={(event) => event.preventDefault()}
      >
        <Input
          label="Search"
          icon={<MagnifyingGlass size={16} />}
          placeholder="Title, region, description…"
          value={q}
          onChange={(event) => update({ q: event.target.value })}
          className="flex-1"
        />
        <Select label="Difficulty" value={difficulty} onChange={(event) => update({ difficulty: event.target.value })} className="sm:w-40">
          <option value="">Any</option>
          <option value="EASY">Easy</option>
          <option value="MODERATE">Moderate</option>
          <option value="HARD">Hard</option>
          <option value="EXTREME">Extreme</option>
        </Select>
        <Select label="Status" value={status} onChange={(event) => update({ status: event.target.value })} className="sm:w-40">
          <option value="">Any</option>
          <option value="PLANNING">Planning</option>
          <option value="CONFIRMED">Confirmed</option>
          <option value="ONGOING">Ongoing</option>
          <option value="COMPLETED">Completed</option>
        </Select>
        <Select
          label={
            <span className="flex items-center gap-1.5">
              <SlidersHorizontal size={13} /> Sort
            </span>
          }
          value={sort}
          onChange={(event) => update({ sort: event.target.value })}
          className="sm:w-44"
        >
          <option value="start_date">Start date</option>
          <option value="-created_at">Newest first</option>
          <option value="title">Title</option>
        </Select>
      </form>

      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((key) => (
            <Skeleton key={key} className="h-56" />
          ))}
        </div>
      ) : (data?.items.length ?? 0) === 0 ? (
        <EmptyState
          icon={<MagnifyingGlass size={28} />}
          title="No treks match"
          note="Try clearing the filters — or come back later, new treks get listed all the time."
        />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {data!.items.map((trek) => (
              <TrekCard key={trek.slug} trek={trek} />
            ))}
          </div>
          <Pagination page={data!.page} pages={data!.pages} onPage={(next) => update({ page: String(next) })} />
        </>
      )}
    </div>
  );
}
