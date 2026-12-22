/** Browse public trips: filters, search and sort live in the query string. */

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { MagnifyingGlass, CheckCircle, SlidersHorizontal, X } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { TrekCard } from "./Landing";
import { TRIP_TYPES } from "../lib/format";
import { EmptyState, Input, Pagination, Select, Skeleton } from "../components/ui";

import { setDocumentMeta } from "../lib/seo";

const DEFAULT_SORT = "start_date";

const INDIAN_STATES = [
  "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
  "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
  "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab",
  "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
  "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
  "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
  "Lakshadweep", "Puducherry",
];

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
    description: "Publicly listed treks and trips — filter by kind (trek or trip), difficulty, state and budget, then request to join.",
    path: "/treks",
  });
  const [params, setParams] = useSearchParams();

  const q = params.get("q") ?? "";
  const kind = params.get("kind") ?? "";
  const difficulty = kind === "TREK" ? params.get("difficulty") ?? "" : "";
  const tripType = kind === "TRIP" ? params.get("trip_type") ?? "" : "";
  const status = params.get("status") ?? "";
  const states = params.getAll("state");
  const budget = params.get("budget") ?? "";
  const sort = params.get("sort") ?? DEFAULT_SORT;
  const page = Number(params.get("page") ?? "1");
  // Completed trips are hidden unless "Show completed" is ticked or the
  // status filter is explicitly set to Completed.
  const showCompleted = params.get("show_completed") === "1" || status === "COMPLETED";

  const budgetPreset = BUDGETS.find((option) => option.key === budget);

  // Debounce the free-text search (also matches host display names server-side).
  const [searchInput, setSearchInput] = useState(q);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (searchInput === q) return;
      const next = new URLSearchParams(params);
      if (searchInput) next.set("q", searchInput);
      else next.delete("q");
      next.delete("page");
      setParams(next, { replace: true });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput, params, q, setParams]);

  const { data, isLoading } = useQuery({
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

  // The header count IS the current view's total (every filter + the
  // show-completed toggle all reflect live); no separate cached count.
  const currentTotal = data?.total ?? null;
  // Any user-touched filter/search: switches the header wording.
  const filtersActive = Boolean(
    q || kind || difficulty || tripType || status || states.length > 0 || budget || sort !== DEFAULT_SORT,
  );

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
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-ink">Browse trips</h1>
          <p className="mt-1 text-sm text-ink-2">
            Publicly listed trips from the community. Search titles, regions or host names. Join links open more.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {/* Live trip count — reflects every filter and the completed toggle. */}
          <div
            className="neu-raised flex items-center gap-2.5 rounded-2xl border border-accent/40 bg-accent/10 px-5 py-2.5"
            aria-live="polite"
            aria-label={`${currentTotal ?? 0} trips in the current view`}
          >
            <span className="text-2xl font-extrabold tabular-nums text-accent drop-shadow-[0_0_12px_rgb(45_212_191/0.45)]">{currentTotal ?? "…"}</span>
            <span className="text-[11px] font-bold uppercase leading-tight tracking-wider text-ink-2">
              trips
              <br />
              {filtersActive ? "matching" : "listed"}
            </span>
          </div>
          <label className="press flex cursor-pointer items-center gap-2 rounded-full border border-line bg-glass-2 px-4 py-2 text-[13px] font-semibold text-ink-2 hover:text-ink">
          <input
            type="checkbox"
            checked={showCompleted}
            onChange={(event) => {
              const next = new URLSearchParams(params);
              if (event.target.checked) next.set("show_completed", "1");
              else next.delete("show_completed");
              setParams(next, { replace: true });
            }}
            className="size-4 accent-[var(--color-accent)]"
          />
          Show completed
        </label>
        </div>
      </header>

      <form
        className="glass grid grid-cols-2 gap-3 rounded-2xl border border-line p-4 sm:flex sm:flex-wrap sm:items-end"
        onSubmit={(event) => event.preventDefault()}
      >
        <Input
          label="Search"
          icon={<MagnifyingGlass size={16} />}
          placeholder="Trip, region or host name…"
          value={searchInput}
          onChange={(event) => setSearchInput(event.target.value)}
          className="col-span-2 sm:flex-1"
        />
        <Select
          label="Type"
          value={kind}
          onChange={(event) =>
            update({ kind: event.target.value, difficulty: "", trip_type: "" })
          }
          className="sm:w-36"
        >
          <option value="">Treks + Trips</option>
          <option value="TREK">Trek</option>
          <option value="TRIP">Trip</option>
        </Select>
        {kind === "TREK" ? (
          <Select
            label="Difficulty"
            value={difficulty}
            onChange={(event) => update({ difficulty: event.target.value })}
            className="sm:w-36"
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
            className="sm:w-44"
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
          className="sm:w-36"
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
          className="col-span-2 sm:w-40"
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
          className="col-span-2 sm:w-48"
        >
          <option value="start_date">Start date — soonest</option>
          <option value="-start_date">Start date — latest</option>
          <option value="-created_at">Newest first</option>
          <option value="title">Name (A–Z)</option>
          <option value="-title">Name (Z–A)</option>
          <option value="-member_count_ann">Most participants</option>
          <option value="member_count_ann">Fewest participants</option>
          <option value="-review_count_ann">Most reviewed</option>
          <option value="-avg_rating_ann">Highest rated</option>
          <option value="-spots_sort_ann">Most spots left</option>
          <option value="spots_sort_ann">Fewest spots left</option>
          <option value="cost_estimate">Budget — lowest</option>
          <option value="-cost_estimate">Budget — highest</option>
        </Select>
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
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((key) => (
            <Skeleton key={key} className="h-72" />
          ))}
        </div>
      ) : (data?.items.length ?? 0) === 0 ? (
        <EmptyState
          icon={<MagnifyingGlass size={28} />}
          title="No trips match"
          note="Try clearing the filters — or come back later, new trips get listed all the time."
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

/* --------------------------- Multi-select states --------------------------- */

/** Checkbox multi-select for states: button + searchable panel.
    Selected states live in the URL as repeated ?state=… params. */
function StateFilter({ states, onChange }: { states: string[]; onChange: (next: string[]) => void }) {
  const [open, setOpen] = useState(false);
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

  return (
    <div className="col-span-2 relative sm:w-52">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
        className="press flex w-full items-center justify-between gap-2 rounded-xl border border-line bg-glass-2 px-3.5 py-2.5 text-left text-sm font-semibold text-ink hover:border-line-strong"
      >
        <span className="min-w-0 flex-1 truncate">
          <span className="mb-0.5 block text-[11px] font-bold uppercase tracking-wide text-muted">State</span>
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
        ) : null}
      </button>

      {open ? (
        <>
          {/* Click-away shield (panel is above it) */}
          <div className="fixed inset-0 z-20" onClick={() => setOpen(false)} aria-hidden />
          <div
            role="listbox"
            aria-multiselectable
            className="glass absolute top-full left-0 z-30 mt-2 flex max-h-72 w-full min-w-64 flex-col gap-2 overflow-hidden rounded-2xl border border-line p-3 shadow-xl"
          >
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search states…"
              className="w-full rounded-xl border border-line bg-glass-2 px-3 py-2 text-sm text-ink outline-none focus:border-accent/50"
            />
            <div className="-mr-1 flex-1 overflow-y-auto pr-1">
              {visible.length === 0 ? (
                <p className="px-2 py-3 text-center text-sm text-muted">No state matches.</p>
              ) : (
                visible.map((name) => (
                  <label
                    key={name}
                    className="press flex cursor-pointer items-center gap-2.5 rounded-xl px-2 py-2 text-sm text-ink-2 hover:bg-glass-2 hover:text-ink"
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
              className="press rounded-xl border border-line bg-glass-2 px-3 py-2 text-[13px] font-semibold text-ink hover:border-line-strong"
            >
              Done{states.length > 0 ? ` (${states.length})` : ""}
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}

