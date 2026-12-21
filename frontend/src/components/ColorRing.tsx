/**
 * ColorRing: a circular hue wheel with a draggable thumb. Click or drag
 * anywhere on the ring to pick a hue (0-360); the inner disc previews the
 * resulting color for the current theme. Fully pointer-based so it works
 * with mouse, touch and pen.
 */

import { useCallback, useRef, useState } from "react";

const RING_SIZE = 128;
const RING_WIDTH = 16;

function hueFromPointer(event: PointerEvent | React.PointerEvent, element: HTMLElement): number {
  const rect = element.getBoundingClientRect();
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  const dx = event.clientX - cx;
  const dy = event.clientY - cy;
  // 0° at the top, clockwise — feels natural like a clock face.
  let angle = (Math.atan2(dx, -dy) * 180) / Math.PI;
  if (angle < 0) angle += 360;
  return Math.round(angle);
}

export function ColorRing({
  hue,
  onPick,
  label,
  previewColor,
  size = RING_SIZE,
}: {
  hue: number | null;
  onPick: (hue: number) => void;
  label: string;
  previewColor: string;
  size?: number;
}) {
  const ringRef = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);

  const pick = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      if (!ringRef.current) return;
      onPick(hueFromPointer(event, ringRef.current));
    },
    [onPick],
  );

  const activeHue = hue ?? 172;
  const thumbAngle = ((activeHue - 90) * Math.PI) / 180;
  const radius = (size - RING_WIDTH) / 2;
  const thumbX = radius * Math.cos(thumbAngle);
  const thumbY = radius * Math.sin(thumbAngle);

  return (
    <div
      ref={ringRef}
      role="slider"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={360}
      aria-valuenow={activeHue}
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key === "ArrowRight" || event.key === "ArrowUp") {
          event.preventDefault();
          onPick((activeHue + 5) % 360);
        }
        if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
          event.preventDefault();
          onPick((activeHue + 355) % 360);
        }
      }}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        setDragging(true);
        pick(event);
      }}
      onPointerMove={(event) => {
        if (dragging) pick(event);
      }}
      onPointerUp={(event) => {
        event.currentTarget.releasePointerCapture(event.pointerId);
        setDragging(false);
      }}
      onPointerCancel={() => setDragging(false)}
      className="relative shrink-0 cursor-pointer touch-none select-none"
      style={{ width: size, height: size }}
    >
      {/* Hue wheel — donut technique: full conic circle with a solid inner
          disc on top. (Masked rings render sub-pixel gaps at the seam
          on some engines — React error #310's ugly cousin.) */}
      <div
        aria-hidden="true"
        className="absolute inset-0 rounded-full"
        style={{
          background: "conic-gradient(red, yellow, lime, cyan, blue, magenta, red)",
          opacity: 0.9,
        }}
      />
      <div
        aria-hidden="true"
        className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border border-line"
        style={{
          width: size - RING_WIDTH * 2,
          height: size - RING_WIDTH * 2,
          background: "var(--color-bg)",
        }}
      />
      {/* Preview disc */}
      <div
        aria-hidden="true"
        className="absolute top-1/2 left-1/2 rounded-full border border-line shadow-inner"
        style={{
          width: size - RING_WIDTH * 2 - 18,
          height: size - RING_WIDTH * 2 - 18,
          transform: "translate(-50%, -50%)",
          background: previewColor,
        }}
      />
      {/* Thumb */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 left-1/2 flex items-center justify-center rounded-full border-2 border-white shadow-lg"
        style={{
          width: RING_WIDTH + 6,
          height: RING_WIDTH + 6,
          transform: `translate(calc(-50% + ${thumbX}px), calc(-50% + ${thumbY}px))`,
          background: `hsl(${activeHue} 72% 50%)`,
          transition: dragging ? "none" : "transform 120ms ease-out",
        }}
      />
    </div>
  );
}

/** Preset hue chips shown under a ring. */
export function HueChips({
  hues,
  activeHue,
  onPick,
  onReset,
  resetLabel,
}: {
  hues: { key: string; label: string; hue: number }[];
  activeHue: number | null;
  onPick: (hue: number) => void;
  onReset?: () => void;
  resetLabel?: string;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {hues.map((preset) => (
        <button
          key={preset.key}
          type="button"
          title={preset.label}
          aria-label={preset.label}
          aria-pressed={activeHue === preset.hue}
          onClick={() => onPick(preset.hue)}
          className={`press flex size-7 items-center justify-center rounded-full ring-offset-2 ring-offset-[var(--color-panel)] ${
            activeHue === preset.hue ? "ring-2 ring-[var(--color-ink)]" : "hover:ring-1 hover:ring-[var(--color-ink)]/40"
          }`}
          style={{ background: `hsl(${preset.hue} 72% 50%)` }}
        >
          {activeHue === preset.hue ? <span className="text-[11px] font-bold text-black/60">✓</span> : null}
        </button>
      ))}
      {onReset ? (
        <button
          type="button"
          onClick={onReset}
          className="press rounded-full border border-line bg-glass-2 px-3 py-1.5 text-[12px] font-semibold text-ink-2 hover:text-ink"
        >
          {resetLabel ?? "Reset"}
        </button>
      ) : null}
    </div>
  );
}
