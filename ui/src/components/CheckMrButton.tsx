import { useMutation, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { postJson } from "@/api/client";
import type { components } from "@/api/schema";
import { Button } from "@/components/ui/button";

type PollResult = components["schemas"]["PollResult"];

function outcome(result: PollResult, id: string): string {
  if (result.merged.includes(id)) return "Merged: the ticket is done.";
  if (result.commented?.includes(id)) return "New review comments: Build will fix them.";
  if (result.changes_requested.includes(id))
    return "Conflicts with the default branch or a failed pipeline: Build will fix them.";
  if (result.waiting?.includes(id))
    return "A run of this ticket is under way: its comments are read once it ends.";
  return "No new comments or approval yet.";
}

/** Check MR: read the ticket's MR now (the runner also checks on a timer): merged → done, new review
 * comments → a Build fix pass. */
export function CheckMrButton({ project, id }: { project: string; id: string }) {
  const queryClient = useQueryClient();
  const check = useMutation({
    mutationFn: () => postJson<PollResult>(`/api/projects/${encodeURIComponent(project)}/poll`, {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
    },
  });
  return (
    <div className="flex items-center gap-3">
      <Button size="sm" variant="outline" disabled={check.isPending} onClick={() => check.mutate()}>
        <RefreshCw aria-hidden className={check.isPending ? "motion-safe:animate-spin" : undefined} />
        Check MR
      </Button>
      {check.isSuccess && <span className="text-muted-foreground text-xs">{outcome(check.data, id)}</span>}
      {check.isError && <span className="text-tone-danger-fg text-xs">{check.error.message}</span>}
    </div>
  );
}
