import { Undo2 } from "lucide-react";

import type { BoardTicket, TicketMove } from "@/api/types";

/** Board order of the stages; a status outside it (blocked, abandoned, awaiting approval) sorts last. */
const ORDER = ["todo", "planned", "built", "verified", "qa", "docs", "review", "done"];

function rank(status: string): number {
  const i = ORDER.indexOf(status);
  return i === -1 ? ORDER.length : i;
}

/** The move took the ticket back to an earlier stage (a re-plan, review comments, a retry). */
export function movedBack(move: TicketMove): boolean {
  return rank(move.to_status) < rank(move.from_status);
}

/** On a card: why the ticket went back to an earlier column. */
export function MovedBack({ ticket }: { ticket: BoardTicket }) {
  const move = ticket.moved;
  if (!move || !movedBack(move)) return null;
  return (
    <span
      data-field="moved"
      title={move.reason}
      className="text-muted-foreground flex items-start gap-1 text-xs"
    >
      <Undo2 aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      <span className="line-clamp-2">{move.reason}</span>
    </span>
  );
}
