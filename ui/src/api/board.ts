import { useMutation, useQueryClient } from "@tanstack/react-query";

import { deleteResource, putJson } from "@/api/client";
import type { Board } from "@/api/types";

/** Drag payload type for a ticket card. */
export const TICKET_DRAG = "application/x-limo-ticket";

function nextUrl(project: string): string {
  return `/api/projects/${encodeURIComponent(project)}/board/next`;
}

/** Pick a ready todo ticket to plan next (`id`), or clear the pick (`null`). */
export function useNextPick(project: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: string | null) => {
      if (id === null) await deleteResource(nextUrl(project));
      else await putJson<Board>(nextUrl(project), { ticket: id });
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["board", project] }),
  });
}
