import { ListStart, Undo2 } from "lucide-react";

import { useNextPick } from "@/api/board";
import { Button } from "@/components/ui/button";

/** Ticket-details button for a todo ticket: pick it to plan next, or clear that pick.
 * Same effect as dragging the card onto Planned (or back to todo). */
export function PlanNextButton(props: { project: string; id: string; picked: boolean }) {
  const pick = useNextPick(props.project);
  return (
    <div className="flex flex-col items-start gap-1.5">
      <Button
        size="sm"
        variant="outline"
        disabled={pick.isPending}
        onClick={() => pick.mutate(props.picked ? null : props.id)}
      >
        {props.picked ? <Undo2 aria-hidden /> : <ListStart aria-hidden />}
        {props.picked ? "Back to todo" : "Plan next"}
      </Button>
      {pick.isError && <p className="text-tone-danger-fg text-sm">{pick.error.message}</p>}
    </div>
  );
}
