/** Markdown text; the parser loads only on pages that show some. */

import { Suspense } from "react";

import { lazyNamed } from "../lib/lazy";

const MarkdownView = lazyNamed(() => import("./MarkdownView"), "MarkdownView");

export function Markdown({ children }: { children: string }) {
  return (
    <Suspense fallback={<p className="text-sm whitespace-pre-line text-ink-2">{children}</p>}>
      <MarkdownView>{children}</MarkdownView>
    </Suspense>
  );
}
