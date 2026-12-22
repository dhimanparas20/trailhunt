/**
 * Landing scene: sky, sun or moon, misty ridgelines and a blazed trail.
 * Colours come from the --hero-* theme vars, so the theme toggle swaps dawn
 * for night without a React re-render. Purely decorative.
 */

import { useEffect, useRef } from "react";

import { RIDGES } from "../lib/ridges";

const STARS = [
  [6, 16], [13, 8], [19, 24], [26, 12], [33, 5], [38, 21], [45, 10], [52, 17], [58, 6],
  [64, 23], [70, 11], [77, 4], [83, 26], [90, 14], [96, 7], [10, 33], [30, 31], [55, 30], [88, 36],
];

const FILLS = ["var(--hero-ridge-1)", "var(--hero-ridge-2)", "var(--hero-ridge-3)", "var(--hero-ridge-4)", "var(--color-bg)"];

export function HeroScene() {
  const root = useRef<HTMLDivElement>(null);

  // Parallax via CSS vars: no React state, so pointer moves never re-render.
  useEffect(() => {
    if (!window.matchMedia("(pointer: fine) and (prefers-reduced-motion: no-preference)").matches) return;
    let frame = 0;
    const onMove = (event: PointerEvent) => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        root.current?.style.setProperty("--px", (event.clientX / window.innerWidth - 0.5).toFixed(3));
        root.current?.style.setProperty("--py", (event.clientY / window.innerHeight - 0.5).toFixed(3));
      });
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.cancelAnimationFrame(frame);
    };
  }, []);

  const depth = (px: number) => ({
    transform: `translate3d(calc(var(--px, 0) * ${px}px), calc(var(--py, 0) * ${px * 0.4}px), 0)`,
  });

  return (
    <div ref={root} aria-hidden="true" className="absolute inset-0 overflow-hidden" style={{ background: "var(--hero-sky)" }}>
      <div className="absolute inset-0" style={{ opacity: "var(--hero-star-opacity)" }}>
        {STARS.map(([left, top], index) => (
          <span
            key={left}
            className="absolute rounded-full bg-white"
            style={{
              left: `${left}%`,
              top: `${top}%`,
              width: index % 4 === 0 ? 3 : 2,
              height: index % 4 === 0 ? 3 : 2,
              animation: `th-twinkle ${3 + (index % 5)}s ease-in-out ${index * 0.2}s infinite`,
            }}
          />
        ))}
      </div>

      <div className="th-scene-layer absolute top-24 left-[74%] size-16 sm:top-[19%] sm:left-[56%] sm:size-28" style={depth(-14)}>
        <div className="size-full rounded-full" style={{ background: "var(--hero-orb)", boxShadow: "var(--hero-orb-halo)" }} />
      </div>

      {RIDGES.map((path, index) => (
        <div key={index} className="th-scene-layer absolute inset-x-[-3%] bottom-0 h-[78%]" style={depth(-(index * index * 2 + 4))}>
          <svg viewBox="0 0 1600 600" preserveAspectRatio="xMidYMax slice" className="size-full">
            <path d={path} fill={FILLS[index]} />
          </svg>
          {index < 4 ? (
            <div
              className="absolute inset-x-[-6%] bottom-0 h-[46%]"
              style={{
                background: "linear-gradient(180deg, transparent, var(--hero-mist))",
                animation: `th-drift ${26 + index * 9}s ease-in-out infinite alternate`,
              }}
            />
          ) : null}
        </div>
      ))}
    </div>
  );
}
