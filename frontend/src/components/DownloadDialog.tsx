/**
 * Bulk download popup: confirm, fetch with progress, save. Phones get a second
 * tap, because the share sheet only opens straight from a tap.
 */

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { DownloadSimple } from "@phosphor-icons/react";

import type { TripHighlight } from "../api/auth";
import { canShareFiles, fetchHighlight, saveFiles } from "../lib/download";
import { useToast } from "./Toast";
import { Button, GlassCard } from "./ui";

export function DownloadDialog({ slug, items, isPublic = false, onClose }: {
  slug: string;
  items: TripHighlight[];
  /** Public trip page: visitors who are not members use the public endpoint. */
  isPublic?: boolean;
  onClose: () => void;
}) {
  const toast = useToast();
  const [done, setDone] = useState(0);
  const [phase, setPhase] = useState<"ask" | "fetching" | "ready">("ask");
  const [files, setFiles] = useState<File[]>([]);
  const closed = useRef(false);
  const firstButton = useRef<HTMLButtonElement>(null);

  const noun = items.some((item) => item.is_video) ? "file" : "photo";
  const count = (n: number) => `${n} ${noun}${n === 1 ? "" : "s"}`;

  useEffect(() => {
    closed.current = false;
    firstButton.current?.focus();
    return () => {
      closed.current = true;
    };
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const start = async () => {
    setPhase("fetching");
    setDone(0);
    const fetched: File[] = [];
    let failed = 0;
    for (const item of items) {
      try {
        fetched.push(await fetchHighlight(slug, item, isPublic));
      } catch {
        failed += 1;
      }
      if (closed.current) return;
      setDone((n) => n + 1);
    }
    if (failed > 0) toast.error(`${count(failed)} could not be downloaded.`);
    if (fetched.length === 0) {
      setPhase("ask");
    } else if (canShareFiles(fetched)) {
      setFiles(fetched);
      setPhase("ready");
    } else {
      onClose();
      await saveFiles(fetched);
      toast.success(`Downloaded ${count(fetched.length)}.`);
    }
  };

  const share = async () => {
    try {
      await navigator.share({ files });
      onClose();
    } catch (error) {
      // Dismissing the share sheet is not a failure; keep the popup open.
      if ((error as Error).name === "AbortError") return;
      onClose();
      await saveFiles(files);
    }
  };

  const title = phase === "ready" ? `${count(files.length)} ready` : `Download ${count(items.length)}?`;

  return createPortal(
    <div role="dialog" aria-modal="true" aria-label={title} onClick={onClose} className="scrim">
      <GlassCard className="rise w-full max-w-sm" onClick={(event) => event.stopPropagation()}>
        <p className="text-lg font-bold text-ink">{title}</p>
        <p className="mt-2 text-sm text-ink-2" aria-live="polite">
          {phase === "ask"
            ? items.length > 1
              ? "You stay on this page. Your browser may ask to allow multiple downloads."
              : "You stay on this page."
            : phase === "fetching"
              ? `Getting ${Math.min(done + 1, items.length)} of ${items.length}…`
              : "Tap Save, then pick where to keep them."}
        </p>
        {phase === "fetching" ? (
          <div className="neu-inset mt-4 h-2.5 overflow-hidden rounded-full">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-300"
              style={{ width: `${(done / items.length) * 100}%` }}
            />
          </div>
        ) : null}
        <div className="mt-5 flex gap-3">
          <Button ref={firstButton} full onClick={onClose}>
            Cancel
          </Button>
          <Button
            full
            variant="primary"
            busy={phase === "fetching"}
            onClick={() => void (phase === "ready" ? share() : start())}
          >
            <DownloadSimple size={16} /> {phase === "ready" ? "Save" : "Download"}
          </Button>
        </div>
      </GlassCard>
    </div>,
    document.body,
  );
}
