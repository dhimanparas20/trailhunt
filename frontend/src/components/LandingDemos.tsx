/**
 * Hands-on samples for the landing page: split a bill, tick a packing list,
 * vote in a poll. Local state only, with made-up example data.
 */

import { useState, type ReactNode } from "react";
import { Backpack, Check, ChartBar, CurrencyInr } from "@phosphor-icons/react";

import { formatMoney } from "../lib/format";
import { Avatar } from "./ui";

function DemoCard({ icon, title, note, className = "", children }: {
  icon: ReactNode;
  title: string;
  note: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={`surface reveal flex flex-col rounded-[1.75rem] p-5 sm:p-7 ${className}`}>
      <div className="flex items-start gap-3.5">
        <span aria-hidden="true" className="neu-xs flex size-11 shrink-0 items-center justify-center rounded-2xl bg-panel text-accent">
          {icon}
        </span>
        <div>
          <h3 className="text-xl font-bold tracking-tight text-ink">{title}</h3>
          <p className="mt-1 max-w-md text-[15px] leading-relaxed text-ink-2">{note}</p>
        </div>
      </div>
      <div className="mt-6 flex flex-1 flex-col justify-end">{children}</div>
    </section>
  );
}

const CREW = ["Asha", "Dev", "Meher", "Kabir", "Tara"];

function SplitDemo() {
  const [amount, setAmount] = useState(6000);
  const [sharing, setSharing] = useState<string[]>(CREW.slice(0, 4));
  const share = sharing.length ? amount / sharing.length : 0;

  return (
    <DemoCard
      className="lg:col-span-3"
      icon={<CurrencyInr size={22} />}
      title="Split it before anyone forgets"
      note="Equal, weighted or exact shares, then the fewest transfers to settle up. Try it: drag the bill, tap who shared."
    >
      <div className="grid items-center gap-5 sm:grid-cols-[1fr_auto]">
        <div>
          <label className="flex items-baseline justify-between text-sm font-semibold text-ink-2">
            Homestay bill
            <span className="tabular font-display text-lg font-bold text-ink">{formatMoney(amount)}</span>
          </label>
          <input
            type="range"
            min={1000}
            max={20000}
            step={500}
            value={amount}
            aria-label="Homestay bill"
            onChange={(event) => setAmount(Number(event.target.value))}
            className="mt-3 h-6 w-full accent-accent"
          />
          <div className="mt-3 flex flex-wrap gap-2">
            {CREW.map((name) => {
              const on = sharing.includes(name);
              return (
                <button
                  key={name}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setSharing((now) => (on ? now.filter((n) => n !== name) : [...now, name]))}
                  className={`press flex min-h-11 items-center gap-2 rounded-full py-1.5 pr-4 pl-1.5 text-sm font-semibold ${
                    on ? "neu-xs bg-panel text-ink" : "neu-inset text-muted"
                  }`}
                >
                  <span className={on ? "" : "opacity-45 grayscale"}>
                    <Avatar name={name} size={30} />
                  </span>
                  {name}
                </button>
              );
            })}
          </div>
        </div>
        <div className="well flex flex-row items-baseline justify-between gap-2 rounded-3xl px-6 py-5 sm:w-44 sm:flex-col sm:items-center sm:text-center" aria-live="polite">
          <span className="tabular font-display text-3xl font-bold text-accent">{formatMoney(share)}</span>
          <span className="text-sm text-ink-2">
            each, {sharing.length} {sharing.length === 1 ? "person" : "people"}
          </span>
        </div>
      </div>
    </DemoCard>
  );
}

const KIT = ["Rain shell", "Headlamp", "Two water bottles", "Thermal layer"];

function PackDemo() {
  const [packed, setPacked] = useState<string[]>([KIT[0], KIT[1]]);
  const percent = Math.round((packed.length / KIT.length) * 100);

  return (
    <DemoCard
      className="lg:col-span-2"
      icon={<Backpack size={22} />}
      title="Nobody brings three stoves"
      note="Personal lists for everyone, shared gear with a name on it."
    >
      <div className="mb-4 flex items-center gap-3">
        <div className="neu-inset h-3 flex-1 overflow-hidden rounded-full" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label="Packed">
          <div className="btn-primary h-full rounded-full transition-[width] duration-500 ease-[var(--ease-soft)]" style={{ width: `${percent}%` }} />
        </div>
        <span className="tabular w-11 text-right text-sm font-bold text-ink">{percent}%</span>
      </div>
      <ul className="grid gap-2">
        {KIT.map((item) => {
          const on = packed.includes(item);
          return (
            <li key={item}>
              <button
                type="button"
                aria-pressed={on}
                onClick={() => setPacked((now) => (on ? now.filter((n) => n !== item) : [...now, item]))}
                className={`press flex min-h-11 w-full items-center gap-3 rounded-2xl px-3.5 text-left text-[15px] font-medium ${
                  on ? "neu-inset text-muted line-through" : "neu-xs bg-panel text-ink"
                }`}
              >
                <span className={`flex size-6 shrink-0 items-center justify-center rounded-lg ${on ? "bg-on text-bg" : "neu-inset"}`}>
                  {on ? <Check size={14} weight="bold" /> : null}
                </span>
                {item}
              </button>
            </li>
          );
        })}
      </ul>
    </DemoCard>
  );
}

const POLL = [
  { text: "Leave at 5 AM, beat the traffic", votes: 4 },
  { text: "Leave at 7 AM, like humans", votes: 3 },
  { text: "Leave tonight, sleep there", votes: 2 },
];

function PollDemo() {
  const [choice, setChoice] = useState<number | null>(null);
  const total = POLL.reduce((sum, option) => sum + option.votes, 0) + (choice === null ? 0 : 1);

  return (
    <DemoCard
      className="lg:col-span-2"
      icon={<ChartBar size={22} />}
      title="Decide in one tap"
      note="Open or anonymous polls that can close themselves on time."
    >
      <div className="grid gap-3">
        {POLL.map((option, index) => {
          const votes = option.votes + (choice === index ? 1 : 0);
          const percent = Math.round((votes / total) * 100);
          return (
            <button
              key={option.text}
              type="button"
              aria-pressed={choice === index}
              onClick={() => setChoice(choice === index ? null : index)}
              className="press neu-inset relative flex min-h-13 items-center justify-between gap-3 overflow-hidden rounded-2xl px-4 text-left text-[15px] font-semibold text-ink"
            >
              <span
                aria-hidden="true"
                className={`absolute inset-y-0 left-0 rounded-2xl transition-[width] duration-500 ease-[var(--ease-soft)] ${choice === index ? "bg-accent/28" : "bg-accent/12"}`}
                style={{ width: `${percent}%` }}
              />
              <span className="relative">{option.text}</span>
              <span className="tabular relative text-sm text-ink-2">{percent}%</span>
            </button>
          );
        })}
      </div>
    </DemoCard>
  );
}

export { DemoCard, PackDemo, PollDemo, SplitDemo };
