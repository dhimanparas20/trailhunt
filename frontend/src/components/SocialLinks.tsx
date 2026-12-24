/** Profile links: one icon, label and safe URL per kind, shared by every profile. */

import {
  EnvelopeSimple,
  FacebookLogo,
  Globe,
  InstagramLogo,
  LinkedinLogo,
  Phone,
  TiktokLogo,
  WhatsappLogo,
  XLogo,
  YoutubeLogo,
} from "@phosphor-icons/react";

import type { HostLink, HostLinkKind } from "../api/host";

const isUrl = (value: string) => /^https?:\/\//i.test(value);
/** A full link as is, or the site's address for a bare @handle. */
const onSite = (prefix: string) => (value: string) =>
  isUrl(value) ? value : `${prefix}${encodeURIComponent(value.replace(/^@/, ""))}`;
const website = (value: string) => (isUrl(value) ? value : `https://${value}`);

export const LINK_META: Record<
  HostLinkKind,
  { label: string; icon: React.ReactNode; href: (value: string) => string }
> = {
  INSTAGRAM: { label: "Instagram", icon: <InstagramLogo size={18} />, href: onSite("https://instagram.com/") },
  YOUTUBE: { label: "YouTube", icon: <YoutubeLogo size={18} />, href: onSite("https://youtube.com/@") },
  LINKEDIN: { label: "LinkedIn", icon: <LinkedinLogo size={18} />, href: onSite("https://linkedin.com/in/") },
  FACEBOOK: { label: "Facebook", icon: <FacebookLogo size={18} />, href: onSite("https://facebook.com/") },
  TIKTOK: { label: "TikTok", icon: <TiktokLogo size={18} />, href: onSite("https://tiktok.com/@") },
  X: { label: "X", icon: <XLogo size={18} />, href: onSite("https://x.com/") },
  WEBSITE: { label: "Website", icon: <Globe size={18} />, href: website },
  WHATSAPP: {
    label: "WhatsApp",
    icon: <WhatsappLogo size={18} />,
    href: (value) => (isUrl(value) ? value : `https://wa.me/${value.replace(/[^\d]/g, "")}`),
  },
  EMAIL: { label: "Email", icon: <EnvelopeSimple size={18} />, href: (value) => `mailto:${value}` },
  PHONE: { label: "Phone", icon: <Phone size={18} />, href: (value) => `tel:${value}` },
  OTHER: { label: "Link", icon: <Globe size={18} />, href: website },
};

export function SocialLinks({ links, className = "" }: { links: HostLink[]; className?: string }) {
  if (links.length === 0) return null;
  return (
    <ul className={`flex flex-wrap gap-2 ${className}`} aria-label="Links">
      {links.map((link) => {
        const meta = LINK_META[link.kind] ?? LINK_META.OTHER;
        return (
          <li key={link.id} className="max-w-full">
            <a
              href={meta.href(link.value)}
              target={link.kind === "EMAIL" || link.kind === "PHONE" ? undefined : "_blank"}
              rel="noopener noreferrer"
              className="press flex min-h-11 items-center gap-2 rounded-full border border-line bg-glass-2 px-3.5 text-[13px] font-semibold text-ink-2 hover:border-line-strong hover:text-ink"
            >
              <span aria-hidden="true" className="shrink-0 text-accent">{meta.icon}</span>
              <span className="truncate">{link.label || meta.label}</span>
            </a>
          </li>
        );
      })}
    </ul>
  );
}
