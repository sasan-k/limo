import { Link2, ListStart } from "lucide-react";

import { TICKET_DRAG } from "@/api/board";

import type { BoardTicket } from "@/api/types";
import { HUE_SOFT, requirementHue } from "@/lib/hues";
import { statusLook, TONE_SURFACE, TONE_TEXT } from "@/lib/status";
import { cn } from "@/lib/utils";

/** Status icon + id on the left, the requirement chip in its hue on the right. */
function IdLine({ ticket }: { ticket: BoardTicket }) {
  const { tone, icon: Icon, spin } = statusLook("ticket", ticket.status);
  return (
    <span className="flex items-center justify-between gap-2 font-mono text-xs">
      <span className="flex items-center gap-1.5 font-medium">
        <Icon
          aria-hidden
          className={cn("size-3.5 shrink-0", TONE_TEXT[tone], spin && "motion-safe:animate-spin")}
        />
        {ticket.id}
      </span>
      <span
        data-field="requirement"
        className={cn("rounded-md px-1.5 leading-5", HUE_SOFT[requirementHue(ticket.requirement)])}
      >
        {ticket.requirement}
      </span>
    </span>
  );
}

function DependsOn({ ids }: { ids: string[] }) {
  if (ids.length === 0) return null;
  return (
    <span className="text-muted-foreground flex items-center gap-1 text-xs">
      <Link2 aria-hidden className="size-3.5" />
      <span>depends on {ids.join(", ")}</span>
    </span>
  );
}

/** Badge on a todo ticket queued for the runner to plan. */
function QueuedBadge() {
  return (
    <span className="text-tone-progress-fg flex items-center gap-1 text-xs font-semibold">
      <ListStart aria-hidden className="size-3.5" />
      queued to plan
    </span>
  );
}

/** One ticket on the board: status icon, id, its requirement document (in that document's hue),
 * title and the tickets it depends on (REQ-40). It glows while an agent works on it. Clicking opens its details.
 * A todo ticket can be dragged onto Planned to queue it for planning. */
export function TicketCard(props: {
  ticket: BoardTicket;
  selected: boolean;
  active?: boolean;
  queued?: boolean;
  onOpen: () => void;
}) {
  const { ticket } = props;
  const { tone } = statusLook("ticket", ticket.status);
  const draggable = ticket.status === "todo";
  return (
    <button
      type="button"
      data-testid={`ticket-${ticket.id}`}
      data-tone={tone}
      data-active={props.active ? "true" : undefined}
      data-queued={props.queued ? "true" : undefined}
      aria-pressed={props.selected}
      draggable={draggable}
      onDragStart={(e) => {
        e.dataTransfer.setData(TICKET_DRAG, ticket.id);
        e.dataTransfer.effectAllowed = "move";
      }}
      onClick={props.onOpen}
      className={cn(
        "text-card-foreground hover:border-ring focus-visible:ring-ring aria-pressed:border-ring aria-pressed:ring-ring flex flex-col gap-2 rounded-md border border-transparent p-3 shadow-2xs text-left outline-none focus-visible:ring-2 aria-pressed:ring-1",
        TONE_SURFACE[tone],
        props.active && "glow-active",
        draggable && "cursor-grab",
      )}
    >
      <IdLine ticket={ticket} />
      {props.queued && <QueuedBadge />}
      <span className="line-clamp-2 text-sm font-medium">{ticket.title}</span>
      <DependsOn ids={ticket.depends_on} />
    </button>
  );
}
