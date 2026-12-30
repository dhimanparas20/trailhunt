/** Where to look when an email from us does not show up. On every screen that sends one. */

import { WarningCircle } from "@phosphor-icons/react";

export function SpamNote({ what = "the email" }: { what?: string }) {
  return (
    <p className="flex items-start gap-2.5 rounded-xl border border-warn/40 bg-warn/10 px-4 py-3 text-left text-[13px] text-ink">
      <WarningCircle size={18} weight="fill" aria-hidden="true" className="mt-px shrink-0 text-warn" />
      <span>
        <b>Check your spam folder too.</b> Our first email often lands there. If you find {what} in spam, mark it as{" "}
        <b>Not spam</b> so the next ones reach your inbox.
      </span>
    </p>
  );
}
