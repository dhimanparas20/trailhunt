/** 404 — themed, plain copy. */

import { Link } from "react-router-dom";
import { Compass } from "@phosphor-icons/react";

import { Button, GlassCard } from "../components/ui";
import { setDocumentMeta } from "../lib/seo";

export function NotFound() {
  setDocumentMeta({ title: "Page not found", description: "That page does not exist.", path: window.location.pathname, noindex: true });
  return (
    <div className="flex min-h-[70vh] items-center justify-center">
      <GlassCard className="rise w-full max-w-md p-8 text-center">
        <span className="mx-auto flex size-14 items-center justify-center rounded-2xl border border-line bg-glass-2 text-accent">
          <Compass size={26} />
        </span>
        <h1 className="mt-4 text-xl font-bold text-ink">Off the trail</h1>
        <p className="mt-2 text-sm text-ink-2">
          That page doesn't exist. The trail back to base starts below.
        </p>
        <Link to="/">
          <Button variant="primary" className="mt-5">
            Back to home
          </Button>
        </Link>
      </GlassCard>
    </div>
  );
}
