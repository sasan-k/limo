import { ListStart, Undo2 } from "lucide-react";

import { useQueue } from "@/api/board";
import { Button } from "@/components/ui/button";

/** Ticket-details button for a todo ticket: queue it for the runner to plan, or take it off the queue.
 * Same effect as dragging the card onto Planned (or back to todo). */
export function QueueButton(props: { project: string; id: string; queued: boolean }) {
  const queue = useQueue(props.project);
  return (
    <div className="flex flex-col items-start gap-1.5">
      <Button
        size="sm"
        variant="outline"
        disabled={queue.isPending}
        onClick={() => queue.mutate({ id: props.id, queued: !props.queued })}
      >
        {props.queued ? <Undo2 aria-hidden /> : <ListStart aria-hidden />}
        {props.queued ? "Back to todo" : "Queue to plan"}
      </Button>
      {queue.isError && <p className="text-tone-danger-fg text-sm">{queue.error.message}</p>}
    </div>
  );
}
