import { useMutation, useQueryClient } from "@tanstack/react-query";

import { deleteResource, putJson } from "@/api/client";
import type { Board } from "@/api/types";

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
