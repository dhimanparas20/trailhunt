/** Markdown renderer for itinerary descriptions (react-markdown + GFM). */

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export function MarkdownView({ children }: { children: string }) {
  return (
    <div className="prose prose-sm max-w-none prose-p:text-ink-2 prose-headings:font-semibold prose-headings:text-ink prose-a:text-accent prose-strong:text-ink prose-li:marker:text-muted prose-code:font-mono prose-code:text-info prose-blockquote:border-l-accent/40 prose-blockquote:text-ink-2">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown>
    </div>
  );
}
