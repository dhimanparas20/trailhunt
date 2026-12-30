/** Landing: a misty dawn hero with search, live trips, how it runs, hands-on samples. */

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  BellSimpleRinging,
  CalendarDots,
  CaretDown,
  Chats,
  Compass,
  CurrencyInr,
  FlagBanner,
  MagnifyingGlass,
  MapPin,
  MapTrifold,
  Mountains,
  SealCheck,
  Users,
} from "@phosphor-icons/react";

import * as api from "../api/auth";
import { HeroScene } from "../components/HeroScene";
import { DemoCard, PackDemo, PollDemo, SplitDemo } from "../components/LandingDemos";
import { PopularTrips } from "../components/PopularTrips";
import { NotificationPrompt } from "../components/NotificationPrompt";
import { TrekCard, TrekCover } from "../components/TrekCard";
import { Avatar, Button, EmptyState, SectionHead, Skeleton } from "../components/ui";
import { FAQ } from "../lib/faq";
import { formatDateRange, formatMoney } from "../lib/format";
import { setDocumentMeta } from "../lib/seo";

const WRAP = "mx-auto w-full max-w-6xl px-4";

/* --------------------------------- Hero ----------------------------------- */

/** The next real trip on the calendar, shown as a glass trail pass. */
function NextTripPass({ trek }: { trek: api.TrekPublic }) {
  return (
    <Link
      to={`/treks/${trek.slug}`}
      className="group glass press hover-lift rise hidden w-[21.5rem] shrink-0 rounded-[2rem] p-3 lg:block"
      style={{ animationDelay: "160ms" }}
    >
      <div className="relative aspect-[5/4] overflow-hidden rounded-[1.4rem]">
        <TrekCover trek={trek} />
        <span className="glass-photo absolute top-3 left-3 rounded-xl px-3 py-1.5 text-[13px] font-semibold">Next up</span>
      </div>
      <div className="px-2.5 pt-4 pb-2">
        <p className="font-display text-xl leading-snug font-bold text-ink">{trek.title}</p>
        <p className="mt-1.5 flex items-center gap-1.5 text-sm text-ink-2">
          <MapPin size={15} weight="fill" className="shrink-0 text-accent" />
          <span className="truncate">{trek.location || "Location to be announced"}</span>
        </p>
        <div className="my-4 border-t-2 border-dashed border-line-strong" />
        <div className="flex items-center justify-between gap-3">
          <span className="flex min-w-0 items-center gap-2.5 text-sm text-ink-2">
            <Avatar name={trek.host_name} url={trek.host_avatar} size={34} />
            <span className="min-w-0">
              <span className="block truncate font-semibold text-ink">{trek.host_name}</span>
              {formatDateRange(trek.start_date, trek.end_date)}
            </span>
          </span>
          {trek.cost_estimate ? (
            <span className="tabular shrink-0 font-display text-xl font-bold text-ink">{formatMoney(trek.cost_estimate)}</span>
          ) : null}
        </div>
      </div>
    </Link>
  );
}

const QUICK_PICKS = [
  { label: "Treks", to: "/treks?kind=TREK" },
  { label: "Road trips and getaways", to: "/treks?kind=TRIP" },
  { label: "Under ₹2.5k", to: "/treks?budget=under-2500" },
];

function Hero({ trekCount, next }: { trekCount: number; next?: api.TrekPublic }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");

  return (
    <section className="relative isolate overflow-hidden">
      <HeroScene />
      <div
        className={`${WRAP} relative flex min-h-[min(100svh,54rem)] items-center justify-between gap-12 pt-28 pb-44 sm:pb-48`}
      >
        <div className="rise w-full max-w-xl">
          <h1
            className="text-[clamp(2.6rem,10.5vw,4.9rem)] leading-[0.98] font-extrabold tracking-[-0.035em]"
            style={{ color: "var(--hero-ink)" }}
          >
            The hunt starts long before the trail.
          </h1>
          <p className="mt-5 max-w-lg text-[1.05rem] leading-relaxed sm:text-lg" style={{ color: "var(--hero-ink-2)" }}>
            Find a trek or trip, join the crew, pack from one list and come home with the bills already split.
          </p>

          <form
            role="search"
            onSubmit={(event) => {
              event.preventDefault();
              navigate(query.trim() ? `/treks?q=${encodeURIComponent(query.trim())}` : "/treks");
            }}
            className="glass mt-7 flex items-center gap-2 rounded-[1.4rem] p-2 focus-within:ring-3 focus-within:ring-accent/35"
          >
            <MagnifyingGlass size={20} className="ml-2.5 shrink-0 text-ink-2" />
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              aria-label="Search trips by name, region or host"
              placeholder="Kedarkantha, Goa, a host…"
              className="min-w-0 flex-1 bg-transparent py-2 text-base text-ink placeholder:text-ink-2 focus:outline-none"
            />
            <Button type="submit" variant="primary" className="px-4 sm:px-6">
              <span className="hidden min-[400px]:inline">Hunt a trip</span>
              <ArrowRight size={18} weight="bold" aria-label="Search" />
            </Button>
          </form>

          <div className="mt-4 flex flex-wrap gap-2">
            {QUICK_PICKS.map((pick) => (
              <Link
                key={pick.to}
                to={pick.to}
                className="press glass flex min-h-10 items-center rounded-full px-4 text-sm font-semibold text-ink hover:text-accent"
              >
                {pick.label}
              </Link>
            ))}
          </div>
          {trekCount > 0 ? (
            <p className="mt-6 text-sm font-medium" style={{ color: "var(--hero-ink-2)" }}>
              {trekCount} upcoming {trekCount === 1 ? "trip" : "trips"} open to everyone, more behind join links.
            </p>
          ) : null}
        </div>
        {next ? <NextTripPass trek={next} /> : null}
      </div>
    </section>
  );
}

/* ------------------------------ How it runs -------------------------------- */

const STEPS = [
  { icon: <Mountains size={22} />, title: "Create the trip", note: "Dates, meeting point, cost. You're the host the moment you save.", rise: "lg:mt-36" },
  { icon: <Users size={22} />, title: "Share one link", note: "Drop it in the group chat. Friends join in a tap, others can request.", rise: "lg:mt-24" },
  { icon: <FlagBanner size={22} />, title: "Pack together", note: "Who carries the tent, who has the stove, who still hasn't packed.", rise: "lg:mt-12" },
  { icon: <CurrencyInr size={22} />, title: "Settle at the top", note: "Log spends on the way. The balances are ready before you're home.", rise: "lg:mt-0" },
];

function Climb() {
  return (
    <section className={WRAP}>
      <SectionHead title="From idea to summit" note="Four steps, one page, no lost messages." />
      <div className="relative">
        <ol className="relative grid gap-4 border-l-2 border-dashed border-accent/50 pl-6 sm:grid-cols-2 sm:border-0 sm:pl-0 lg:grid-cols-4 lg:items-start">
          {STEPS.map((step, index) => (
            <li key={step.title} className={`reveal relative ${step.rise}`}>
              <span aria-hidden="true" className="absolute top-8 -left-[2.05rem] size-3.5 rounded-full bg-accent ring-4 ring-bg sm:hidden" />
              <div className="surface rounded-[1.6rem] p-5">
                <div className="flex items-center justify-between">
                  <span aria-hidden="true" className="btn-primary flex size-11 items-center justify-center rounded-2xl">{step.icon}</span>
                  <span className="tabular font-display text-3xl font-extrabold text-ink/15">{index + 1}</span>
                </div>
                <h3 className="mt-4 text-lg font-bold text-ink">{step.title}</h3>
                <p className="mt-1.5 text-[15px] leading-relaxed text-ink-2">{step.note}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

const EXTRAS = [
  { icon: <Chats size={20} />, title: "Private host chat", note: "Ask the awkward question without the whole group watching." },
  { icon: <SealCheck size={20} />, title: "Answers that stick", note: "Q&A on the trip page, with host replies highlighted." },
  { icon: <CalendarDots size={20} />, title: "Day-by-day plan", note: "Altitude, distance and stays, plus your PDF or markdown files." },
  { icon: <MapTrifold size={20} />, title: "Exact meeting point", note: "Pinned on a live map with a Google Maps link." },
  { icon: <BellSimpleRinging size={20} />, title: "Pings that matter", note: "Approvals, polls and new expenses as browser alerts." },
];

/* -------------------------------- Landing ---------------------------------- */

export function Landing() {
  setDocumentMeta({
    title: "TrailHunt: plan treks & trips, pack smart, split expenses",
    description: "Hunt your next adventure: hosts publish the plan, packing lists and join links; participants pack together, vote in polls, chat with hosts and split expenses fairly.",
    path: "/",
    jsonLd: [
      {
        "@type": "FAQPage",
        mainEntity: FAQ.map(({ question, answer }) => ({
          "@type": "Question",
          name: question,
          acceptedAnswer: { "@type": "Answer", text: answer },
        })),
      },
    ],
  });
  const { data, isLoading } = useQuery({
    queryKey: ["public-treks", "featured"],
    queryFn: () => api.listPublicTreks({ sort: "start_date", page: 1, page_size: 6, upcoming: true, hide_completed: true }),
  });

  const featured = data?.items.slice(0, 6) ?? [];

  return (
    <div className="flex flex-col gap-20 sm:gap-28">
      <div>
        <Hero trekCount={data?.total ?? 0} next={featured[0]} />

        {/* The shelf overlaps the last ridge, so the scene runs into the page. */}
        <section className="relative -mt-24 sm:-mt-28">
          <div className={WRAP}>
            <SectionHead
              title="Leaving soon"
              action={
                <Link to="/treks" className="press flex min-h-11 items-center gap-2 rounded-full bg-glass-2 px-5 text-sm font-semibold text-ink hover:text-accent">
                  See every trip <ArrowRight size={16} weight="bold" />
                </Link>
              }
            />
          </div>
          {isLoading ? (
            <div className={`${WRAP} grid gap-5 sm:grid-cols-2 lg:grid-cols-3`}>
              {[0, 1, 2].map((key) => (
                <Skeleton key={key} className="h-96" />
              ))}
            </div>
          ) : featured.length === 0 ? (
            <div className={WRAP}>
              <EmptyState
                icon={<Compass size={28} />}
                title="No listed trips yet"
                note="Hosts are still drafting their plans. Check back soon, or start your own trip."
              />
            </div>
          ) : (
            <div className="shelf mx-auto max-w-6xl px-4 pt-2 pb-8 sm:grid sm:grid-cols-2 sm:gap-6 sm:overflow-visible lg:grid-cols-3">
              {featured.map((trek) => (
                <TrekCard key={trek.slug} trek={trek} />
              ))}
            </div>
          )}
          <div className={WRAP}>
            <NotificationPrompt />
          </div>
        </section>
      </div>

      <PopularTrips />

      <Climb />

      <section className={WRAP}>
        <SectionHead
          title="Go on, press the buttons"
          note="These are working samples of what your crew gets inside a trip."
        />
        <div className="grid gap-5 lg:grid-cols-5">
          <SplitDemo />
          <PackDemo />
          <PollDemo />
          <DemoCard
            className="lg:col-span-3"
            icon={<Compass size={22} />}
            title="And the quiet stuff"
            note="The small things that keep a group moving."
          >
            <ul className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
              {EXTRAS.map((extra) => (
                <li key={extra.title} className="flex gap-3">
                  <span aria-hidden="true" className="mt-0.5 shrink-0 text-accent">{extra.icon}</span>
                  <p className="text-[15px] leading-relaxed text-ink-2">
                    <span className="block font-semibold text-ink">{extra.title}</span>
                    {extra.note}
                  </p>
                </li>
              ))}
            </ul>
          </DemoCard>
        </div>
      </section>

      <section className={WRAP}>
        <SectionHead title="Good to know" />
        <div className="surface rounded-[1.75rem] px-5 py-2 sm:px-8">
          {FAQ.map(({ question, answer }) => (
            <details key={question} className="group border-t border-line first:border-0">
              <summary className="flex min-h-14 cursor-pointer list-none items-center justify-between gap-4 py-3 font-semibold text-ink [&::-webkit-details-marker]:hidden">
                <h3>{question}</h3>
                <CaretDown size={18} weight="bold" aria-hidden="true" className="shrink-0 text-accent transition-transform group-open:rotate-180" />
              </summary>
              <p className="max-w-3xl pb-5 text-[15px] leading-relaxed text-ink-2">{answer}</p>
            </details>
          ))}
        </div>
      </section>

      <section className={WRAP}>
        <div className="surface reveal relative isolate overflow-hidden rounded-[2.25rem]">
          <HeroScene />
          <div className="relative flex min-h-[24rem] flex-col items-center px-6 pt-14 pb-32 text-center">
            <h2
              className="max-w-xl text-[clamp(2rem,7vw,3.4rem)] leading-[1.02] font-extrabold tracking-[-0.03em]"
              style={{ color: "var(--hero-ink)" }}
            >
              Got a route in mind?
            </h2>
            <p className="mt-3 max-w-md text-base sm:text-lg" style={{ color: "var(--hero-ink-2)" }}>
              Put up the page, share the link and let the crew assemble itself.
            </p>
            <Link to="/organize/new" className="press btn-primary mt-7 inline-flex min-h-13 items-center gap-2 rounded-2xl px-7 font-semibold">
              Start a trip <ArrowRight size={18} weight="bold" />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
