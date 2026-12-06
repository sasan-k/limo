import { Undo2 } from "lucide-react";

import type { BoardTicket, TicketMove } from "@/api/types";
import { formatTime, statusLabel } from "@/lib/format";

/** Board order of the stages; a status outside it (blocked, abandoned, awaiting approval) sorts last. */
const ORDER = ["todo", "planned", "built", "verified", "review", "done"];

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

function who(move: TicketMove): string {
  if (move.by === "limo") return "Limo";
  if (move.by === "fx") return "fx";
  return `${move.by} run`;
}

/** In the ticket details: every status change, newest first, with who made it and why. */
export function TicketHistory({ moves }: { moves: TicketMove[] }) {
  return (
    <section aria-label="history" className="flex flex-col gap-2">
      <h3 className="text-hue-4-fg text-sm font-semibold">History</h3>
      {moves.length === 0 ? (
        <p className="text-muted-foreground text-sm">No moves yet.</p>
      ) : (
        <ol className="flex flex-col gap-2">
          {moves.map((m, i) => (
            <li key={`${m.at}-${i}`} data-field="move" className="flex flex-col gap-0.5 text-sm">
              <span className="text-muted-foreground text-xs">
                {formatTime(m.at)} · {who(m)}
              </span>
              <span className="font-medium">
                {statusLabel(m.from_status)} → {statusLabel(m.to_status)}
              </span>
              <span className="text-muted-foreground">{m.reason}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
