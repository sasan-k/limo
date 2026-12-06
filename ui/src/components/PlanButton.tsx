import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";

import { postJson } from "@/api/client";
import type { Board } from "@/api/types";
import { Button } from "@/components/ui/button";

/** Plan on the planning column: one plan run plans every ticket there without a plan; the runner then
 * builds each planned ticket once its dependencies are done. */
export function PlanButton(props: { project: string; count: number; batch: Board["batch"] }) {
  const { project, count, batch } = props;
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
        title="Plan every ticket in this column in one plan run"
        onClick={() => plan.mutate()}
      >
        <Sparkles aria-hidden />
        {batch ? `Planning ${batch.tickets.length}…` : `Plan ${count}`}
      </Button>
      {batch?.status === "queued" && (
        <span className="text-muted-foreground text-xs">Waiting for a free agent slot.</span>
      )}
      {plan.isError && <span className="text-tone-danger-fg text-xs">{plan.error.message}</span>}
    </div>
  );
}
