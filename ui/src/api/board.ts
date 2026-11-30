import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { deleteResource, getJson, putJson } from "@/api/client";
import type { Board } from "@/api/types";
import type { BoardFilter } from "@/lib/boardFilter";

/** Drag payload type for a ticket card. */
export const TICKET_DRAG = "application/x-limo-ticket";

function queueUrl(project: string, id: string): string {
  return `/api/projects/${encodeURIComponent(project)}/board/queue/${encodeURIComponent(id)}`;
}

/** Queue a todo ticket for the runner to plan (`queued: true`), or take it off the queue. */
export function useQueue(project: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, queued }: { id: string; queued: boolean }) => {
      if (queued) await putJson<Board>(queueUrl(project, id), {});
      else await deleteResource(queueUrl(project, id));
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["board", project] }),
  });
}

/** Board URL; `requirement` only when chosen, `text` only when not blank (api.md › board). */
export function boardPath(project: string, filter: BoardFilter): string {
  const params = new URLSearchParams();
  if (filter.requirement !== null) params.set("requirement", filter.requirement);
  const text = filter.text.trim();
  if (text) params.set("text", text);
  const query = params.toString();
  return `/api/projects/${encodeURIComponent(project)}/board${query ? `?${query}` : ""}`;
}

/** Filtered board of one project; keeps the previous board while a new filter loads. */
export function useBoard(project: string, filter: BoardFilter) {
  const path = boardPath(project, filter);
  return useQuery({
    queryKey: ["board", project, "filtered", path],
    queryFn: () => getJson<Board>(path),
    placeholderData: (previous: Board | undefined) => previous,
  });
}
