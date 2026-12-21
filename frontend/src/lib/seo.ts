/**
 * SPA document metadata: updates <title>, description, canonical and the
 * Open Graph/Twitter tags as the user navigates. Route-level AEO/SEO for a
 * client-rendered app — static defaults live in index.html.
 */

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
}: {
  title: string;
  description: string;
  path?: string;
  image?: string | null;
}) {
  const fullTitle = path === "/" ? title : `${title} · ${SITE}`;
  const url = `${HOME_URL.replace(/\/$/, "")}${path === "/" ? "" : path}`;

  document.title = fullTitle;
  upsertMeta('meta[name="description"]', "name", "description", description);

  upsertMeta('meta[property="og:title"]', "property", "og:title", fullTitle);
  upsertMeta('meta[property="og:description"]', "property", "og:description", description);
  upsertMeta('meta[property="og:url"]', "property", "og:url", url);
  upsertMeta('meta[name="twitter:title"]', "name", "twitter:title", fullTitle);
  upsertMeta('meta[name="twitter:description"]', "name", "twitter:description", description);

  if (image) {
    upsertMeta('meta[property="og:image"]', "property", "og:image", image);
    upsertMeta('meta[name="twitter:image"]', "name", "twitter:image", image);
  }

  let canonical = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (!canonical) {
    canonical = document.createElement("link");
    canonical.setAttribute("rel", "canonical");
    document.head.appendChild(canonical);
  }
  canonical.setAttribute("href", url);
}
