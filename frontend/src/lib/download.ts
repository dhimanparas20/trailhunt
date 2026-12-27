/** Saving trip media to the device without ever leaving the page. */

import { apiBlob } from "../api/client";
import type { TripHighlight } from "../api/auth";

const EXTENSIONS: Record<string, string> = {
  "image/jpeg": "jpg",
  "image/png": "png",
  "image/webp": "webp",
  "image/gif": "gif",
  "video/mp4": "mp4",
  "video/webm": "webm",
  "video/quicktime": "mov",
};

/** Fetch one highlight through the API: the CDN sends no CORS headers, so the
    page is not allowed to read `image_url` / `video_url` itself. */
export async function fetchHighlight(slug: string, highlight: TripHighlight, isPublic: boolean): Promise<File> {
  const blob = await apiBlob(
    `/api/v1/treks/${isPublic ? "public/" : ""}${slug}/highlights/${highlight.id}/download/`,
  );
  const extension = EXTENSIONS[blob.type] ?? (highlight.is_video ? "mp4" : "jpg");
  return new File([blob], `trailhunt-highlight-${highlight.id}.${extension}`, { type: blob.type });
}

/** Save one file that only signed-in people may read. */
export async function downloadFile(path: string, name: string): Promise<void> {
  const blob = await apiBlob(path);
  await saveFiles([new File([blob], name, { type: blob.type })]);
}

/** Phones save through the share sheet ("Save 5 Images"): iOS drops all but
    one of several downloads. Desktops download files directly. */
export function canShareFiles(files: File[]): boolean {
  return window.matchMedia("(pointer: coarse)").matches && Boolean(navigator.canShare?.({ files }));
}

export async function saveFiles(files: File[]): Promise<void> {
  for (const [index, file] of files.entries()) {
    // Browsers swallow downloads fired in the same instant.
    if (index > 0) await new Promise((resolve) => window.setTimeout(resolve, 400));
    const href = URL.createObjectURL(file);
    const anchor = document.createElement("a");
    anchor.href = href;
    anchor.download = file.name;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    // Safari reads the blob after the click returns.
    window.setTimeout(() => URL.revokeObjectURL(href), 60_000);
  }
}
