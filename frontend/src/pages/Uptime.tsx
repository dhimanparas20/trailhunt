/** /uptime: whether each part of TrailHunt works, recent problems and releases. */

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { CheckCircle, CircleDashed, XCircle } from "@phosphor-icons/react";

import { getUptime, type PartState, type RunOutcome, type Uptime as UptimeData } from "../api/uptime";
import { GlassCard, Skeleton } from "../components/ui";
import { formatDate, formatDateTime } from "../lib/format";
import { setDocumentMeta } from "../lib/seo";

const MARKS = {
  up: { Icon: CheckCircle, tone: "text-on" },
  down: { Icon: XCircle, tone: "text-danger" },
  skipped: { Icon: CircleDashed, tone: "text-muted" },
} as const;
const STATE_NAMES: Record<PartState, string> = { up: "Working", down: "Not working", skipped: "Not checked" };
const OUTCOMES: Record<RunOutcome, [PartState, string]> = {
  ok: ["up", "Passed"],
  failed: ["down", "Failed"],
  running: ["skipped", "Running"],
  other: ["skipped", "Stopped"],
};

function Mark({ state, text }: { state: PartState; text: string }) {
  const { Icon, tone } = MARKS[state];
  return (
    <span className="inline-flex items-center gap-2 font-bold text-ink">
      <Icon size={20} weight="fill" className={`shrink-0 ${tone}`} aria-hidden="true" /> {text}
    </span>
  );
}

/** One bar per day for 30 days, plus the share of checks that passed. */
function Bars({ days }: { days: UptimeData["parts"][number]["days"] }) {
  const passed = days.reduce((sum, day) => sum + day.up, 0);
  const all = passed + days.reduce((sum, day) => sum + day.bad, 0);
  return (
    <>
      <div className="mt-3 flex h-8 gap-0.5" aria-hidden="true">
        {days.map(({ date, up, bad }) => {
          const total = up + bad;
          const tone = !total ? "bg-line-strong/40" : !bad ? "bg-on" : bad / total < 0.1 ? "bg-warn" : "bg-danger";
          return (
            <span
              key={date}
              title={`${formatDate(date)}: ${total ? `${up} of ${total} checks passed` : "no checks"}`}
              className={`min-w-0 flex-1 rounded-sm ${tone}`}
            />
          );
        })}
      </div>
      <p className="mt-2 text-sm text-muted">
        {all ? `${Number(((passed / all) * 100).toFixed(1))}% of ${all} checks passed in 30 days` : "No checks yet."}
      </p>
    </>
  );
}

const ROW = "flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line py-3 first:border-0";

export function Uptime() {
  useEffect(() => {
    setDocumentMeta({
      title: "Site status",
      description: "Whether TrailHunt is working, with recent problems and releases.",
      path: "/uptime",
    });
    // A status page has no place in search results.
    const robots = document.head.querySelector<HTMLMetaElement>('meta[name="robots"]');
    const before = robots?.content;
    if (robots) robots.content = "noindex";
    return () => {
      if (robots && before) robots.content = before;
    };
  }, []);

  const { data, isPending, isError } = useQuery({
    queryKey: ["uptime"],
    queryFn: getUptime,
    retry: 1,
    refetchInterval: (query) =>
      query.state.status === "error" || query.state.data?.delivery?.tests.some((run) => run.outcome === "running")
        ? 60_000
        : 10 * 60_000,
  });

  if (isPending) return <Skeleton className="mx-auto h-96 max-w-3xl" />;

  // A failed refresh means the API is down now, whatever the last answer said.
  const report = isError ? undefined : data;
  const names = Object.fromEntries((report?.parts ?? []).map((part) => [part.key, part.name]));

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5">
      <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] text-ink sm:text-4xl">Site status</h1>

      <GlassCard>
        <div role="status" className="text-lg sm:text-xl">
          <Mark
            state={report?.ok ? "up" : "down"}
            text={report ? (report.ok ? "Everything is working" : "Some parts are not working") : "TrailHunt is not answering"}
          />
        </div>
        <p className="mt-1 text-sm text-muted">
          {!report
            ? "The website opens, but its server can't be reached. We try again every minute."
            : report.checked_at
              ? `Last checked ${formatDateTime(report.checked_at)}`
              : "No checks yet."}
        </p>
      </GlassCard>

      <GlassCard className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold text-ink">TrailHunt website</h2>
        <Mark state="up" text="Working" />
      </GlassCard>

      {report?.parts.map((part) => (
        <GlassCard key={part.key}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-bold text-ink">{part.name}</h2>
            <Mark state={part.state} text={STATE_NAMES[part.state]} />
          </div>
          {part.days.length > 0 ? <Bars days={part.days} /> : null}
        </GlassCard>
      ))}

      {report ? (
        <GlassCard>
          <h2 className="text-lg font-bold text-ink">Recent problems</h2>
          {report.problems.length === 0 ? (
            <p className="mt-2 text-muted">No problems recorded.</p>
          ) : (
            <ul className="mt-2">
              {report.problems.map((problem, index) => (
                <li key={index} className={ROW}>
                  <span className="text-ink">
                    <b>{names[problem.part] ?? problem.part}</b>{" "}
                    <span className="text-sm text-muted">{formatDateTime(problem.t)}</span>
                  </span>
                  <Mark state={problem.to} text={problem.to === "up" ? "Working again" : STATE_NAMES[problem.to]} />
                </li>
              ))}
            </ul>
          )}
        </GlassCard>
      ) : null}

      {report && report.checks.length > 0 ? (
        <GlassCard>
          <details>
            <summary className="flex min-h-11 cursor-pointer items-center font-bold text-accent">Latest checks</summary>
            <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Latest checks">
              <table className="w-full text-sm text-ink-2">
                <thead>
                  <tr className="text-left text-muted">
                    <th className="py-2 pr-4 font-semibold">Time</th>
                    {report.parts.map((part) => (
                      <th key={part.key} className="py-2 pr-4 font-semibold">{part.name}</th>
                    ))}
                    <th className="py-2 font-semibold">Reply time</th>
                  </tr>
                </thead>
                <tbody>
                  {report.checks.map((check) => (
                    <tr key={check.t} className="border-t border-line">
                      <td className="py-2 pr-4 whitespace-nowrap">{formatDateTime(check.t)}</td>
                      {report.parts.map((part) => (
                        <td key={part.key} className="py-2 pr-4 whitespace-nowrap">
                          {STATE_NAMES[check[part.key] as PartState]}
                        </td>
                      ))}
                      <td className="tabular py-2 whitespace-nowrap">{check.ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </GlassCard>
      ) : null}

      <GlassCard>
        <h2 className="text-lg font-bold text-ink">Releases</h2>
        <ul className="mt-2 text-ink">
          {report ? (
            <li className={ROW}>
              <span>
                <b>Version {report.version}</b>{" "}
                {report.built_at ? <span className="text-sm text-muted">{formatDateTime(report.built_at)}</span> : null}
              </span>
              <Mark state="up" text="Live" />
            </li>
          ) : null}
          <li className={ROW}>
            <span>Website built</span>
            <span className="text-sm text-muted">{formatDateTime(__BUILT_AT__)}</span>
          </li>
          {/* The first entry is the live one shown above. */}
          {report?.releases.slice(1).map((release) => (
            <li key={`${release.version} ${release.t}`} className={ROW}>
              <span>Version {release.version}</span>
              <span className="text-sm text-muted">{formatDateTime(release.t)}</span>
            </li>
          ))}
          {report?.delivery?.tests.map((run) => (
            <li key={run.t} className={ROW}>
              <span>
                Tests <span className="text-sm text-muted">{formatDateTime(run.t)}</span>
              </span>
              <Mark state={OUTCOMES[run.outcome][0]} text={OUTCOMES[run.outcome][1]} />
            </li>
          ))}
          {report?.delivery ? (
            <li className={ROW}>
              {report.delivery.outside.ok + report.delivery.outside.failed > 0
                ? `Checks from outside: ${report.delivery.outside.ok} passed, ${report.delivery.outside.failed} failed`
                : "No checks from outside yet."}
            </li>
          ) : null}
        </ul>
      </GlassCard>
    </div>
  );
}
