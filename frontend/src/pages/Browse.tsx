/** Browse public trips: filters, search and sort live in the query string. */

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { CaretDown, MagnifyingGlass, CheckCircle, SlidersHorizontal, X } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { TrekCard } from "../components/TrekCard";
import { TRIP_TYPES, INDIAN_STATES } from "../lib/format";
import { Button, Dialog, EmptyState, Input, LoadError, Pagination, Select, Skeleton } from "../components/ui";

import { breadcrumbs, setDocumentMeta } from "../lib/seo";
import { countSearch } from "../lib/visits";

const DEFAULT_SORT = "start_date";
/** Old links may carry the removed participant sorts: map them to the closest one left. */
const RETIRED_SORTS: Record<string, string> = {
  "-member_count_ann": "spots_sort_ann",
  member_count_ann: "-spots_sort_ann",
};

/** Budget presets → min_cost / max_cost params. */
const BUDGETS: { key: string; label: string; min?: string; max?: string }[] = [
  { key: "", label: "Any budget" },
  { key: "under-2500", label: "Under ₹2.5k", max: "2500" },
  { key: "2500-5000", label: "₹2.5k – ₹5k", min: "2500", max: "5000" },
  { key: "5000-10000", label: "₹5k – ₹10k", min: "5000", max: "10000" },
  { key: "10000-plus", label: "₹10k +", min: "10000" },
];

export function Browse() {

  setDocumentMeta({
    title: "Browse treks & trips across India",
    description: "Publicly listed treks and trips: filter by kind (trek or trip), difficulty, state and budget, then request to join.",
    path: "/treks",
    jsonLd: [breadcrumbs(["Home", "/"], ["Trips", "/treks"])],
  });
  const [params, setParams] = useSearchParams();

  const q = params.get("q") ?? "";
  const kind = params.get("kind") ?? "";
  const difficulty = kind === "TREK" ? params.get("difficulty") ?? "" : "";
  const tripType = kind === "TRIP" ? params.get("trip_type") ?? "" : "";
  const status = params.get("status") ?? "";
  const states = params.getAll("state");
  const budget = params.get("budget") ?? "";
  const rawSort = params.get("sort") ?? DEFAULT_SORT;
  const sort = RETIRED_SORTS[rawSort] ?? rawSort;
  const page = Number(params.get("page") ?? "1");
  // Completed trips are hidden unless "Show completed" is ticked or the
  // status filter is explicitly set to Completed.
  const showCompleted = params.get("show_completed") === "1" || status === "COMPLETED";

  const budgetPreset = BUDGETS.find((option) => option.key === budget);

  // Debounce the free-text search (also matches host display names server-side).
  const [searchInput, setSearchInput] = useState(q);
  // Phones: filters fold away so trips are on the first screen.
  const [showFilters, setShowFilters] = useState(false);
  // Back, a link or "Reset" changed the address: the box follows. Our own
  // writes are skipped, or letters typed meanwhile would be lost.
  const written = useRef(q);
  useEffect(() => {
    if (q === written.current) return;
    written.current = q;
    setSearchInput(q);
  }, [q]);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (searchInput === q) return;
      written.current = searchInput;
      const next = new URLSearchParams(params);
      if (searchInput) next.set("q", searchInput);
      else next.delete("q");
      next.delete("page");
      setParams(next, { replace: true });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput, params, q, setParams]);

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["public-treks", q, kind, difficulty, tripType, status, states, budget, sort, page, showCompleted],
    queryFn: () =>
      api.listPublicTreks({
        q,
        kind,
        difficulty,
        trip_type: tripType,
        status,
        state: states,
        min_cost: budgetPreset?.min,
        max_cost: budgetPreset?.max,
        hide_completed: !showCompleted,
        sort,
        page,
      }),
  });

  // Count a search once typing has stopped, not every letter on the way.
  const counted = useRef("");
  const found = isFetching ? undefined : data?.total;
  useEffect(() => {
    const term = q.trim();
    if (term.length < 2 || found === undefined || counted.current === term) return;
    const timer = window.setTimeout(() => {
      counted.current = term;
      countSearch(term, found);
    }, 1200);
    return () => window.clearTimeout(timer);
  }, [q, found]);

  // The header count IS the current view's total (every filter + the
  // show-completed toggle all reflect live); no separate cached count.
  const currentTotal = data?.total ?? null;
  // Any user-touched filter/search: switches the header wording.
  const filtersActive = Boolean(
    q || kind || difficulty || tripType || status || states.length > 0 || budget || sort !== DEFAULT_SORT,
  );

  // Filters living in the fold-out panel (kind and search are always visible).
  const foldedCount =
    [difficulty, tripType, status, budget].filter(Boolean).length +
    (states.length > 0 ? 1 : 0) +
    (sort !== DEFAULT_SORT ? 1 : 0) +
    (params.get("show_completed") === "1" ? 1 : 0);

  /** Replace the whole ?state=… set (checkbox multi-select). */
  const setStates = (next: string[]) => {
    const search = new URLSearchParams(params);
    search.delete("state");
    for (const name of next) search.append("state", name);
    search.delete("page");
    setParams(search, { replace: true });
  };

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
        <h1 className="text-[clamp(2rem,7vw,3rem)] leading-tight font-extrabold tracking-[-0.03em] text-ink">Browse trips</h1>
        <p className="mt-1 text-base text-ink-2" aria-live="polite">
          <span className="tabular font-bold text-accent">{currentTotal ?? "…"}</span>{" "}
          {currentTotal === 1 ? "trip" : "trips"} {filtersActive ? "matching" : "open to everyone"}
        </p>
      </header>

      {/* z-20: the states menu must open over the trip cards below. */}
      <form className="surface relative z-20 rounded-[1.75rem] p-3 sm:p-4" onSubmit={(event) => event.preventDefault()}>
        <div className="flex flex-col gap-3 md:flex-row md:items-center">
          <Input
            type="search"
            aria-label="Search trips by name, region or host"
            icon={<MagnifyingGlass size={18} />}
            placeholder="Trip, region or host"
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            className="md:flex-1"
          />
          <div className="flex items-center gap-2">
            <div className="neu-inset flex min-w-0 flex-1 rounded-2xl p-1" role="group" aria-label="Trip kind">
              {[
                { value: "", label: "All" },
                { value: "TREK", label: "Treks" },
                { value: "TRIP", label: "Trips" },
              ].map((option) => (
                <button
                  key={option.label}
                  type="button"
                  aria-pressed={kind === option.value}
                  onClick={() => update({ kind: option.value, difficulty: "", trip_type: "" })}
                  className="tab-key flex-1 px-3 sm:px-4"
                >
                  {option.label}
                </button>
              ))}
            </div>
            <Button
              aria-label={foldedCount > 0 ? `Filters, ${foldedCount} active` : "Filters"}
              aria-expanded={showFilters}
              aria-controls="trip-filters"
              onClick={() => setShowFilters((open) => !open)}
              className="min-h-13 px-4 md:hidden"
            >
              <SlidersHorizontal size={18} />
              <span className="hidden min-[360px]:inline">Filters</span>
              {foldedCount > 0 ? (
                <span className="btn-primary tabular flex size-5.5 items-center justify-center rounded-full text-xs font-bold">
                  {foldedCount}
                </span>
              ) : null}
            </Button>
          </div>
        </div>

        <div
          id="trip-filters"
          className={`${showFilters ? "grid" : "hidden md:grid"} rise mt-4 grid-cols-2 gap-3 border-t border-line pt-4 md:grid-cols-3 lg:grid-cols-5`}
        >
        {kind === "TREK" ? (
          <Select
            label="Difficulty"
            value={difficulty}
            onChange={(event) => update({ difficulty: event.target.value })}
            className="min-w-0"
          >
            <option value="">Any</option>
            <option value="EASY">Easy</option>
            <option value="MODERATE">Moderate</option>
            <option value="HARD">Hard</option>
            <option value="EXTREME">Extreme</option>
          </Select>
        ) : kind === "TRIP" ? (
          <Select
            label="Trip type"
            value={tripType}
            onChange={(event) => update({ trip_type: event.target.value })}
            className="min-w-0"
          >
            <option value="">Any</option>
            {/* "Other (write your own)" is a host-form write-in — hosts type
                their own text there, so filtering for it finds nothing. */}
            {TRIP_TYPES.filter((entry) => entry.value !== "Other").map((entry) => (
              <option key={entry.value} value={entry.value}>
                {entry.label}
              </option>
            ))}
          </Select>
        ) : null}
        <Select
          label="Status"
          value={status}
          onChange={(event) => update({ status: event.target.value })}
          className="min-w-0"
        >
          <option value="">Any</option>
          <option value="PLANNING">Planning</option>
          <option value="CONFIRMED">Confirmed</option>
          <option value="ONGOING">Ongoing</option>
          <option value="COMPLETED">Completed</option>
        </Select>
        {/* Multi-select states — checkbox panel (repeated ?state= params). */}
        <StateFilter states={states} onChange={setStates} />
        <Select
          label="Budget"
          value={budget}
          onChange={(event) => update({ budget: event.target.value })}
          className="min-w-0"
        >
          {BUDGETS.map((option) => (
            <option key={option.key || "any"} value={option.key}>
              {option.label}
            </option>
          ))}
        </Select>
        <Select
          label={
            <span className="flex items-center gap-1.5">
              <SlidersHorizontal size={13} /> Sort
            </span>
          }
          value={sort}
          onChange={(event) => update({ sort: event.target.value })}
          className="col-span-2 md:col-span-1 min-w-0"
        >
          <option value="start_date">Start date: soonest</option>
          <option value="-start_date">Start date: latest</option>
          <option value="-created_at">Newest first</option>
          <option value="title">Name (A–Z)</option>
          <option value="-title">Name (Z–A)</option>
          <option value="-review_count_ann">Most reviewed</option>
          <option value="-avg_rating_ann">Highest rated</option>
          <option value="-spots_sort_ann">Most spots left</option>
          <option value="spots_sort_ann">Fewest spots left</option>
          <option value="cost_estimate">Budget: lowest</option>
          <option value="-cost_estimate">Budget: highest</option>
        </Select>
          <label className="col-span-2 flex min-h-12 cursor-pointer items-center gap-3 self-end text-[15px] font-medium text-ink-2 md:col-span-1">
            <input
              type="checkbox"
              checked={showCompleted}
              onChange={(event) => {
                const next = new URLSearchParams(params);
                if (event.target.checked) next.set("show_completed", "1");
                else next.delete("show_completed");
                next.delete("page");
                setParams(next, { replace: true });
              }}
            />
            Show completed
          </label>
        </div>
      </form>

      {/* Active filter indicator + reset */}
      {filtersActive ? (
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm text-muted">
            {data?.total ?? 0} trip{(data?.total ?? 0) === 1 ? "" : "s"} found
            {states.length === 1
              ? ` in ${states[0]}`
              : states.length > 1
                ? ` in ${states.length} states`
                : ""}
            {budget ? ` · ${BUDGETS.find((b) => b.key === budget)?.label}` : ""}
          </p>
          <button
            type="button"
            onClick={() => {
              setSearchInput("");
              setParams(new URLSearchParams(), { replace: true });
            }}
            className="press flex items-center gap-1.5 rounded-full border border-line bg-glass-2 px-4 py-2 text-[13px] font-semibold text-ink-2 hover:border-line-strong hover:text-ink"
          >
            <X size={14} /> Reset filters
          </button>
        </div>
      ) : null}

      {isLoading ? (
        <div className="grid gap-5 sm:grid-cols-2 sm:gap-6 lg:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((key) => (
            <Skeleton key={key} className="h-96" />
          ))}
        </div>
      ) : !data ? (
        <LoadError title="Couldn't load trips" busy={isFetching} onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={<MagnifyingGlass size={28} />}
          title="No trips match"
          note="Try clearing a filter or two, or check back later for new listings."
        />
      ) : (
        <>
          <div className="grid gap-5 sm:grid-cols-2 sm:gap-6 lg:grid-cols-3">
            {data.items.map((trek) => (
              <TrekCard key={trek.slug} trek={trek} fromSearch={q !== ""} />
            ))}
          </div>
          <Pagination
            page={data.page}
            pages={data.pages}
            onPage={(next) => {
              update({ page: String(next) });
              window.scrollTo(0, 0);
            }}
          />
        </>
      )}
    </div>
  );
}

/* --------------------------- Multi-select states --------------------------- */

/** Checkbox multi-select for states: button + searchable panel.
    Selected states live in the URL as repeated ?state=… params. */
function StateFilter({ states, onChange }: { states: string[]; onChange: (next: string[]) => void }) {
  const [open, setOpen] = useState(false);
  const [phone, setPhone] = useState(false);
  const [search, setSearch] = useState("");

  const visible = INDIAN_STATES.filter((name) =>
    name.toLowerCase().includes(search.trim().toLowerCase()),
  );

  const toggle = (name: string) => {
    onChange(states.includes(name) ? states.filter((s) => s !== name) : [...states, name]);
  };

  const summary =
    states.length === 0
      ? "All states & UTs"
      : states.length === 1
        ? states[0]
        : `${states.length} states selected`;

  useEffect(() => {
    if (!open || phone) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, phone]);

  const panel = (
    <>
      <input
        type="search"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
        placeholder="Search states…"
        aria-label="Search states"
        className="w-full rounded-2xl border border-line bg-glass-2 px-3 py-2.5 text-base text-ink outline-none md:py-2 md:text-sm focus:border-accent/50"
      />
      <div className="-mr-1 flex-1 overflow-y-auto pr-1">
        {visible.length === 0 ? (
          <p className="px-2 py-3 text-center text-sm text-muted">No state matches.</p>
        ) : (
          visible.map((name) => (
            <label
              key={name}
              className="press flex cursor-pointer items-center gap-2.5 rounded-xl px-2 py-2.5 text-[15px] text-ink-2 md:py-2 md:text-sm hover:bg-glass-2 hover:text-ink"
            >
              <input
                type="checkbox"
                checked={states.includes(name)}
                onChange={() => toggle(name)}
                className="size-4 shrink-0 accent-[var(--color-accent)]"
              />
              <span className="min-w-0 flex-1 truncate">{name}</span>
              {states.includes(name) ? <CheckCircle size={15} className="shrink-0 text-accent" /> : null}
            </label>
          ))
        )}
      </div>
      <button
        type="button"
        onClick={() => setOpen(false)}
        className="press min-h-11 shrink-0 rounded-2xl border border-line bg-glass-2 px-3 py-2 text-[13px] md:min-h-0 font-semibold text-ink hover:border-line-strong"
      >
        Done{states.length > 0 ? ` (${states.length})` : ""}
      </button>
    </>
  );

  return (
    <div className="relative min-w-0">
      <span className="mb-1.5 block text-[13px] font-semibold text-ink-2">State</span>
      <button
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => {
          setPhone(window.matchMedia("(max-width: 47.99rem)").matches);
          setOpen((was) => !was);
        }}
        className="well flex h-12 w-full items-center justify-between gap-2 rounded-2xl pr-3 pl-4 text-left text-[15px] text-ink"
      >
        <span className="min-w-0 flex-1 truncate">
          {summary}
        </span>
        {states.length > 0 ? (
          <span
            role="button"
            tabIndex={0}
            aria-label="Clear state filter"
            onClick={(event) => {
              event.stopPropagation();
              onChange([]);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.stopPropagation();
                onChange([]);
              }
            }}
            className="press flex size-6 shrink-0 items-center justify-center rounded-full border border-line text-muted hover:text-ink"
          >
            <X size={12} />
          </span>
        ) : (
          <CaretDown size={14} weight="bold" className="shrink-0 text-muted" />
        )}
      </button>

      {open && phone
        ? // Phones: a bottom sheet, clear of the screen edge and the dock.
          <Dialog title="Choose states" header={false} className="flex h-[70dvh] max-w-md flex-col gap-3" onClose={() => setOpen(false)}>
            {panel}
          </Dialog>
        : null}
      {open && !phone ? (
        <>
          {/* Click-away shield (panel is above it) */}
          <div className="fixed inset-0 z-20" onClick={() => setOpen(false)} aria-hidden />
          <div className="surface neu-raised-lg absolute top-full left-0 z-30 mt-2 flex max-h-80 w-76 flex-col gap-2 overflow-hidden rounded-3xl p-3">
            {panel}
          </div>
        </>
      ) : null}
    </div>
  );
}

