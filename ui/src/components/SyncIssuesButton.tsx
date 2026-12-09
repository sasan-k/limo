import { useMutation, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { postJson } from "@/api/client";
import type { IssueSync } from "@/api/types";
import { Button } from "@/components/ui/button";

function outcome(result: IssueSync): string {
  if (result.created === 0 && result.updated === 0) return "Issues are up to date.";
  return `${result.created} created, ${result.updated} updated.`;
}

/** Sync issues: create or rewrite every confirmed (queued) or planned ticket's issue (title, spec description, status label) now, without
 * stepping the board, so it starts no run. The runner also syncs on every step. */
export function SyncIssuesButton({ project }: { project: string }) {
  const queryClient = useQueryClient();
  const sync = useMutation({
    mutationFn: () => postJson<IssueSync>(`/api/projects/${encodeURIComponent(project)}/issues/sync`, {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
    },
  });
  return (
    <div className="flex items-center gap-3">
      <Button
        size="sm"
        variant="outline"
        disabled={sync.isPending}
        title="Create or rewrite every ticket's issue on the repo host now; starts no run"
        onClick={() => sync.mutate()}
      >
        <RefreshCw aria-hidden className={sync.isPending ? "motion-safe:animate-spin" : undefined} />
        Sync issues
      </Button>
      {sync.isSuccess && <span className="text-muted-foreground text-xs">{outcome(sync.data)}</span>}
      {sync.isError && <span className="text-tone-danger-fg text-xs">{sync.error.message}</span>}
    </div>
  );
}
