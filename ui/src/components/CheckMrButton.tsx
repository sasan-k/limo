import { useMutation, useQueryClient } from "@tanstack/react-query";

import { postJson } from "@/api/client";
import type { components } from "@/api/schema";

type PollResult = components["schemas"]["PollResult"];

/** What a Check MR found for this ticket, in words. */
export function mrOutcome(result: PollResult, id: string): string {
  if (result.merged.includes(id)) return "Merged: the ticket is done.";
  if (result.commented?.includes(id)) return "New review comments: Build will fix them.";
  if (result.changes_requested.includes(id))
    return "Conflicts with the default branch or a failed pipeline: Build will fix them.";
  if (result.waiting?.includes(id))
    return "A run of this ticket is under way: its comments are read once it ends.";
  return "No new comments or approval yet.";
}

/** Check MR: read the project's MRs now (the runner also checks on a timer): merged → done, new review
 * comments → a Build fix pass. */
export function useCheckMr(project: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => postJson<PollResult>(`/api/projects/${encodeURIComponent(project)}/poll`, {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
    },
  });
}
