import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";

import { postJson } from "@/api/client";
import type { Board } from "@/api/types";
import { Button } from "@/components/ui/button";

/** The queued tickets with no plan yet, and those sent back to Plan (none while a batch plans: it writes a
 * plan before its ticket is planned). */
function toPlan({ queued, revisions = [], batch }: Board): { count: number; replans: number } {
  const again = new Set(revisions);
  return { count: queued.filter((id) => !again.has(id)).length, replans: batch ? 0 : again.size };
}

/** Plan on the planning column: one plan run plans every ticket there without a plan; the runner then
 * builds each planned ticket once its dependencies are done. Tickets sent back to Plan have a plan:
 * the runner plans those again itself. */
export function PlanButton({ project, board }: { project: string; board: Board }) {
  const { batch } = board;
  const { count, replans } = toPlan(board);
  const queryClient = useQueryClient();
  const plan = useMutation({
    mutationFn: () => postJson(`/api/projects/${encodeURIComponent(project)}/plan`, {}),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
      void queryClient.invalidateQueries({ queryKey: ["agent-cards"] });
    },
  });
  return (
    <div className="flex flex-col gap-1 px-1">
      <Button
        size="sm"
        variant="outline"
        disabled={count === 0 || plan.isPending || !!batch}
        title="Plan every ticket in this column that has no plan yet, in one plan run"
        onClick={() => plan.mutate()}
      >
        <Sparkles aria-hidden />
        {batch ? `Planning ${batch.tickets.length}…` : `Plan ${count}`}
      </Button>
      {batch?.status === "queued" && (
        <span className="text-muted-foreground text-xs">Waiting for a free agent slot.</span>
      )}
      {replans > 0 && (
        <span className="text-muted-foreground text-xs">
          {`${replans} to re-plan: starts by itself, or open it › ⋯ › Re-plan now.`}
        </span>
      )}
      {plan.isError && <span className="text-tone-danger-fg text-xs">{plan.error.message}</span>}
    </div>
  );
}
