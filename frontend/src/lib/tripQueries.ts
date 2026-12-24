/** The queries that also work without signal, shared by the pages and the pre-fetch. */

import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import * as api from "../api/auth";
import * as content from "../api/content";
import { applyChecklist, applyShared, offlineFirst } from "./offline";

// "always": run even when the browser says offline, so the saved copy is read.
const networkMode = "always" as const;

export const tripQueries = {
  trek: (slug: string) => ({
    queryKey: ["trek", slug],
    queryFn: () => offlineFirst(slug, "trek", () => api.getTrek(slug)),
    networkMode,
  }),
  checklist: (slug: string, grouped: boolean) => ({
    queryKey: ["my-checklist", slug, grouped],
    queryFn: () =>
      offlineFirst(slug, `checklist:${grouped}`, () => content.getMyChecklist(slug, grouped), (data) =>
        applyChecklist(slug, data),
      ),
    networkMode,
  }),
  personal: (slug: string) => ({
    queryKey: ["my-personal-items", slug],
    queryFn: () => offlineFirst(slug, "personal", () => content.listPersonalItems(slug)),
    networkMode,
  }),
  shared: (slug: string) => ({
    queryKey: ["all-shared-items", slug],
    queryFn: () => offlineFirst(slug, "shared", () => content.listGeneralItems(slug), (data) => applyShared(slug, data)),
    networkMode,
  }),
  days: (slug: string) => ({
    queryKey: ["itinerary-days", slug],
    queryFn: () => offlineFirst(slug, "days", () => content.listDays(slug)),
    networkMode,
  }),
  files: (slug: string) => ({
    queryKey: ["itinerary-files", slug],
    queryFn: () => offlineFirst(slug, "files", () => content.listFiles(slug)),
    networkMode,
  }),
  fileContent: (slug: string, id: number) => ({
    queryKey: ["itinerary-file-content", slug, id],
    queryFn: () => offlineFirst(slug, `file:${id}`, () => content.fetchFileContent(slug, id)),
    networkMode,
  }),
};

/** Opening a trip saves its checklist and itinerary, visited tabs or not. */
export function useSaveTripForOffline(slug: string, ready: boolean) {
  const queryClient = useQueryClient();
  useEffect(() => {
    if (!ready) return;
    void (async () => {
      await Promise.all(
        [
          tripQueries.checklist(slug, true),
          tripQueries.checklist(slug, false),
          tripQueries.personal(slug),
          tripQueries.shared(slug),
          tripQueries.days(slug),
        ].map((query) => queryClient.prefetchQuery(query as Parameters<typeof queryClient.prefetchQuery>[0])),
      );
      const files = await queryClient.fetchQuery(tripQueries.files(slug)).catch(() => null);
      for (const file of files?.items ?? []) {
        if (file.kind === "MARKDOWN") await queryClient.prefetchQuery(tripQueries.fileContent(slug, file.id));
      }
    })();
  }, [slug, ready, queryClient]);
}
