import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Hammer } from "lucide-react";

import { postJson } from "@/api/client";
import type { TicketDetail } from "@/api/types";
import { Button } from "@/components/ui/button";

function useStartBuild(project: string, id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postJson<{ reason: string }>(
        `/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(id)}/build`,
        {},
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
    },
  });
}

/** Start build on a planned ticket not yet built: it builds now, beside the runner's own ticket and outside
 * the active ticket limit (until done). Disabled while a ticket it depends on is not done. */
export function StartBuildButton({ project, detail }: { project: string; detail: TicketDetail }) {
  const { ticket } = detail;
  const start = useStartBuild(project, ticket.id);
  const running = detail.runs.some((r) => r.status === "queued" || r.status === "running");
  if (ticket.status !== "planned" || running) return null;
  if (detail.started)
    return (
      <p className="text-muted-foreground text-sm">
        Started by you: it builds outside the active ticket limit until done.
      </p>
    );
  if (ticket.build_tries > 0) return null;
  const waiting = detail.waiting_on;
  return (
    <div className="flex flex-col items-start gap-1.5">
      <Button
        size="sm"
        variant="outline"
        disabled={start.isPending || waiting.length > 0}
        onClick={() => start.mutate()}
      >
        <Hammer aria-hidden />
        Start build
      </Button>
      {waiting.length > 0 && (
        <p className="text-muted-foreground text-xs">Waits for {waiting.join(", ")} to be done.</p>
      )}
      {start.isSuccess && start.data.reason === "run_active" && (
        <p className="text-muted-foreground text-xs">Starts once a run slot frees.</p>
      )}
      {start.isError && <p className="text-tone-danger-fg text-sm">{start.error.message}</p>}
    </div>
  );
}
