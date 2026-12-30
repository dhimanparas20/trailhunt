/**
 * SPA document metadata: updates <title>, description, canonical and the
 * Open Graph/Twitter tags as the user navigates. Route-level AEO/SEO for a
 * client-rendered app; static defaults live in index.html. Crawlers that do not
 * run JavaScript get the same facts from backend/treks/share.py.
 */

import { formatDateRange, formatMoney } from "./format";

const SITE = "TrailHunt";
const HOME_URL = "https://trailhunt.in/";

function upsertMeta(selector: string, attr: "name" | "property", key: string, content: string) {
  let tag = document.head.querySelector<HTMLMetaElement>(selector);
  if (!tag) {
    tag = document.createElement("meta");
    tag.setAttribute(attr, key);
    document.head.appendChild(tag);
  }
  tag.setAttribute("content", content);
}

export function setDocumentMeta({
  title,
  description,
  path = "/",
  image,
  noindex = false,
  jsonLd,
}: {
  title: string;
  description: string;
  path?: string;
  image?: string | null;
  /** Keep this page out of search results. */
  noindex?: boolean;
  /** schema.org nodes about this page. */
  jsonLd?: object[];
}) {
  const fullTitle = path === "/" ? title : `${title} · ${SITE}`;
  const url = `${HOME_URL.replace(/\/$/, "")}${path}`;

  document.title = fullTitle;
  upsertMeta('meta[name="description"]', "name", "description", description);

  upsertMeta('meta[property="og:title"]', "property", "og:title", fullTitle);
  upsertMeta('meta[property="og:description"]', "property", "og:description", description);
  upsertMeta('meta[property="og:url"]', "property", "og:url", url);
  upsertMeta('meta[name="twitter:title"]', "name", "twitter:title", fullTitle);
  upsertMeta('meta[name="twitter:description"]', "name", "twitter:description", description);

  const picture = image || `${HOME_URL}og-image.png`;
  upsertMeta('meta[property="og:image"]', "property", "og:image", picture);
  upsertMeta('meta[name="twitter:image"]', "name", "twitter:image", picture);
  upsertMeta('meta[name="robots"]', "name", "robots", noindex ? "noindex" : "index, follow, max-image-preview:large");

  let data = document.head.querySelector<HTMLScriptElement>("script#page-data");
  if (!jsonLd) data?.remove();
  else {
    if (!data) {
      data = document.createElement("script");
      data.id = "page-data";
      data.type = "application/ld+json";
      document.head.appendChild(data);
    }
    data.textContent = JSON.stringify({ "@context": "https://schema.org", "@graph": jsonLd });
  }

  let canonical = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (!canonical) {
    canonical = document.createElement("link");
    canonical.setAttribute("rel", "canonical");
    document.head.appendChild(canonical);
  }
  canonical.setAttribute("href", url);
}

/** Where the page sits, for the trail search engines show above a result. */
export function breadcrumbs(...steps: [name: string, path: string][]) {
  return {
    "@type": "BreadcrumbList",
    itemListElement: steps.map(([name, path], index) => ({
      "@type": "ListItem",
      position: index + 1,
      name,
      item: new URL(path, HOME_URL).toString(),
    })),
  };
}

/** One line about a trip. The facts come first: many hosts write little or nothing. */
export function tripSummary(trek: {
  location: string;
  start_date: string | null;
  end_date: string | null;
  cost_estimate: string | null;
  description: string;
}) {
  const facts = [
    trek.location,
    formatDateRange(trek.start_date, trek.end_date),
    Number(trek.cost_estimate) ? `${formatMoney(trek.cost_estimate)} per person` : "",
  ].filter(Boolean);
  const text = `${facts.join(" · ")}. ${trek.description}`.trim();
  return text.length > 200 ? `${text.slice(0, 199).trimEnd()}…` : text;
}
