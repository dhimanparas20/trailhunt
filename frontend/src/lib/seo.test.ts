import { beforeEach, describe, expect, it } from "vitest";

import html from "../../index.html?raw";
import landing from "../pages/Landing.tsx?raw";
import { breadcrumbs, setDocumentMeta, tripSummary } from "./seo";

const meta = (name: string) => document.head.querySelector<HTMLMetaElement>(`meta[name="${name}"], meta[property="${name}"]`)?.content;
const canonical = () => document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]')?.href;
const page = { title: "A trip", description: "Text", path: "/treks/a" };

describe("page metadata", () => {
  beforeEach(() => {
    document.head.innerHTML = "";
  });

  it("names the page's own address", () => {
    setDocumentMeta(page);
    expect(canonical()).toBe("https://trailhunt.in/treks/a");
    setDocumentMeta({ ...page, path: "/" });
    expect(canonical()).toBe("https://trailhunt.in/");
    expect(document.title).toBe("A trip");
  });

  it("leaves nothing of the last page behind", () => {
    setDocumentMeta({ ...page, noindex: true, image: "https://x.test/a.jpg", jsonLd: [breadcrumbs(["Home", "/"])] });
    expect(meta("robots")).toBe("noindex");
    expect(document.querySelector("#page-data")?.textContent).toContain("BreadcrumbList");
    setDocumentMeta(page);
    expect(meta("robots")).toContain("index, follow");
    expect(meta("og:image")).toBe("https://trailhunt.in/og-image.png");
    expect(document.querySelector("#page-data")).toBeNull();
  });

  it("describes a trip even when the host wrote nothing", () => {
    const trek = { location: "Manali", start_date: null, end_date: null, cost_estimate: "3000.00", description: "" };
    expect(tripSummary(trek)).toBe("Manali · Dates to be decided · ₹3,000 per person.");
    expect(tripSummary({ ...trek, description: "a".repeat(400) })).toHaveLength(200);
  });
});

describe("index.html, for crawlers that do not run the app", () => {
  const data = JSON.parse(html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)![1]);
  const description = html.match(/name="description"\s+content="([^"]+)"/)![1];

  it("describes the organization, the site and the app", () => {
    expect(data["@graph"].map((node: { "@type": string }) => node["@type"])).toEqual(["Organization", "WebSite", "WebApplication"]);
  });

  it("has the same description as the home page", () => {
    expect(landing).toContain(description);
  });

  it("names no address of its own, because it answers every address", () => {
    expect(html).not.toMatch(/rel="canonical"|property="og:url"/);
  });
});
