/** Itinerary: day-by-day plan + uploaded plan files (.md rendered, PDFs downloadable). */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { CalendarDots, FilePdf, FileText, TrashSimple } from "@phosphor-icons/react";

import * as content from "../../api/content";
import { useToast } from "../../components/Toast";
import { ApiError } from "../../api/client";
import { formatBytes, formatDate } from "../../lib/format";
import { Markdown } from "../../components/Markdown";
import { useWorkspace } from "./TrekWorkspace";
import { Button, EmptyState, GlassCard, SectionTitle, Skeleton } from "../../components/ui";

export function ItineraryPage() {
  const { trek, slug } = useWorkspace();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [openFileId, setOpenFileId] = useState<number | null>(null);

  const days = useQuery({
    queryKey: ["itinerary-days", slug],
    queryFn: () => content.listDays(slug),
  });
  const files = useQuery({
    queryKey: ["itinerary-files", slug],
    queryFn: () => content.listFiles(slug),
  });
  const markdown = useQuery({
    queryKey: ["itinerary-file-content", slug, openFileId],
    queryFn: () => content.fetchFileContent(slug, openFileId!),
    enabled: openFileId !== null,
  });

  const removeFile = useMutation({
    mutationFn: (id: number) => content.deleteFile(slug, id),
    onSuccess: () => {
      toast.success("File removed.");
      setOpenFileId(null);
      void queryClient.invalidateQueries({ queryKey: ["itinerary-files", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the file."),
  });

  return (
    <div className="flex flex-col gap-6">
      <section>
        <SectionTitle icon={<CalendarDots size={20} />}>Day by day</SectionTitle>
        {days.isLoading ? (
          <div className="flex flex-col gap-3">
            {[0, 1, 2].map((key) => (
              <Skeleton key={key} className="h-28" />
            ))}
          </div>
        ) : (days.data?.items.length ?? 0) === 0 ? (
          <EmptyState title="No itinerary days yet" note="The organizers are still shaping the plan." />
        ) : (
          <ol className="flex flex-col gap-3">
            {days.data!.items.map((day) => (
              <li key={day.id}>
                <GlassCard>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-accent/15 font-mono text-sm font-semibold text-accent">
                      {day.day_number}
                    </span>
                    <h3 className="flex-1 font-bold text-ink">{day.title}</h3>
                    {day.date ? <span className="text-xs text-muted">{formatDate(day.date)}</span> : null}
                  </div>
                  {day.description ? (
                    <div className="mt-3">
                      <Markdown>{day.description}</Markdown>
                    </div>
                  ) : null}
                  <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-muted">
                    {day.altitude_m ? <span>⛰ {day.altitude_m.toLocaleString("en-IN")} m</span> : null}
                    {day.distance_km ? <span>→ {day.distance_km} km</span> : null}
                    {day.stay ? <span>🛏 {day.stay}</span> : null}
                  </div>
                  {day.notes ? <p className="mt-2 text-sm text-ink-2">{day.notes}</p> : null}
                </GlassCard>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section>
        <SectionTitle icon={<FileText size={20} />}>Plan files</SectionTitle>
        {files.isLoading ? (
          <Skeleton className="h-24" />
        ) : (files.data?.items.length ?? 0) === 0 ? (
          <EmptyState title="No plan files yet" note="Markdown and PDF plans uploaded by the organizers appear here." />
        ) : (
          <div className="flex flex-col gap-3">
            {files.data!.items.map((file) => (
              <GlassCard key={file.id} className="flex flex-wrap items-center gap-3">
                <span className={`flex size-10 items-center justify-center rounded-xl ${file.kind === "PDF" ? "bg-danger/15 text-danger" : "bg-accent/15 text-accent"}`}>
                  {file.kind === "PDF" ? <FilePdf size={20} /> : <FileText size={20} />}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold text-ink">{file.title}</p>
                  <p className="text-xs text-muted">
                    {file.filename} · {formatBytes(file.size_bytes)} · by {file.uploaded_by_name}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {file.kind === "MARKDOWN" ? (
                    <Button
                      variant="secondary"
                      className="min-h-9 px-3.5"
                      onClick={() => setOpenFileId(openFileId === file.id ? null : file.id)}
                    >
                      {openFileId === file.id ? "Hide" : "Read"}
                    </Button>
                  ) : null}
                  <a href={content.fileDownloadUrl(slug, file.id)} target="_blank" rel="noopener noreferrer">
                    <Button variant="secondary" className="min-h-9 px-3.5">
                      Open
                    </Button>
                  </a>
                  {trek.is_host ? (
                    <Button
                      variant="danger"
                      className="min-h-9 px-3"
                      aria-label={`Delete ${file.title}`}
                      busy={removeFile.isPending && removeFile.variables === file.id}
                      onClick={() => removeFile.mutate(file.id)}
                    >
                      <TrashSimple size={15} />
                    </Button>
                  ) : null}
                </div>

                {openFileId === file.id ? (
                  <div className="w-full rounded-xl border border-line bg-glass-2 p-4">
                    {markdown.isLoading ? (
                      <Skeleton className="h-32" />
                    ) : markdown.data ? (
                      <Markdown>{markdown.data.content}</Markdown>
                    ) : (
                      <p className="text-sm text-muted">Could not load the file content.</p>
                    )}
                  </div>
                ) : null}
              </GlassCard>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
