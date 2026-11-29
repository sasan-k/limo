import { useQuery } from "@tanstack/react-query";
import { useCallback, useState, type DragEvent } from "react";

import { TICKET_DRAG, useNextPick } from "@/api/board";
import { getJson } from "@/api/client";
import type { AgentCard, Board, BoardTicket } from "@/api/types";
import { ErrorNote, Loading } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { ProjectGate } from "@/components/ProjectGate";
import { TicketCard } from "@/components/TicketCard";
import { TicketView } from "@/components/TicketView";
import { PAGE_ICON } from "@/lib/icons";
import { statusLook, TONE_BADGE, TONE_SOLID } from "@/lib/status";
import { cn } from "@/lib/utils";

/** Drop target props for a column: a ticket card dropped here calls `onDrop` with its id. */
function useDropTarget(onDrop: ((id: string) => void) | undefined) {
  const [over, setOver] = useState(false);
  if (onDrop === undefined) return { over: false, handlers: {} };
  const accepts = (e: DragEvent) => e.dataTransfer.types.includes(TICKET_DRAG);
  const handlers = {
    onDragOver: (e: DragEvent) => {
      if (!accepts(e)) return;
      e.preventDefault();
      setOver(true);
    },
    onDragLeave: () => setOver(false),
    onDrop: (e: DragEvent) => {
      setOver(false);
      const id = e.dataTransfer.getData(TICKET_DRAG);
      if (id) onDrop(id);
    },
  };
  return { over, handlers };
}

function ColumnHeader({ status, count }: { status: string; count: number }) {
  const { tone } = statusLook("ticket", status);
  return (
    <h2 className="flex items-center gap-2 px-1 pt-1 text-sm font-semibold">
      <span aria-hidden className={cn("size-2 rounded-full", TONE_SOLID[tone])} />
      {status}
      <span
        className={cn(
          "ml-auto rounded-full border px-2 text-xs leading-5 font-semibold tabular-nums",
          TONE_BADGE[tone],
        )}
      >
        {count}
      </span>
    </h2>
  );
}

function Column(props: {
  status: string;
  tickets: BoardTicket[];
  selected: string | null;
  active: ReadonlySet<string>;
  next: string | null;
  onOpen: (id: string) => void;
  onDrop?: (id: string) => void;
}) {
  const { over, handlers } = useDropTarget(props.onDrop);
  return (
    <section
      aria-label={props.status}
      data-drop-over={over ? "true" : undefined}
      className={cn(
        "bg-muted flex w-64 shrink-0 flex-col gap-2 rounded-lg p-2.5 outline-2 outline-transparent outline-dashed",
        over && "outline-ring",
      )}
      {...handlers}
    >
      <ColumnHeader status={props.status} count={props.tickets.length} />
      {props.tickets.map((ticket) => (
        <TicketCard
          key={ticket.id}
          ticket={ticket}
          selected={ticket.id === props.selected}
          active={props.active.has(ticket.id)}
          next={ticket.id === props.next}
          onOpen={() => props.onOpen(ticket.id)}
        />
      ))}
    </section>
  );
}

/** The column a ticket shows in: the picked todo ticket sits in Planned until it is planned. */
function shownIn(ticket: BoardTicket, next: string | null): string {
  return ticket.id === next ? "planned" : ticket.status;
}

/** Drop handlers per column: Planned picks a ticket to plan next, todo clears the pick. */
function dropFor(status: string, board: Board, pick: (id: string | null) => void) {
  if (status === "planned") return (id: string) => pick(id);
  if (status === "todo")
    return (id: string) => {
      if (id === board.next) pick(null);
    };
  return undefined;
}

function useActiveTickets(project: string): ReadonlySet<string> {
  const agents = useQuery({
    queryKey: ["agent-cards"],
    queryFn: () => getJson<AgentCard[]>("/api/agent-cards"),
  });
  return new Set(
    (agents.data ?? []).flatMap((a) =>
      a.state === "active" && a.project === project && a.ticket ? [a.ticket] : [],
    ),
  );
}

function Columns(props: {
  project: string;
  board: Board;
  selected: string | null;
  onOpen: (id: string) => void;
}) {
  const active = useActiveTickets(props.project);
  const pick = useNextPick(props.project);
  const { statuses, tickets, next = null } = props.board;
  return (
    <>
      {pick.isError && <ErrorNote message={pick.error.message} />}
      <div className="flex gap-3 overflow-x-auto pb-2">
        {statuses.map((status) => (
          <Column
            key={status}
            status={status}
            tickets={tickets.filter((t) => shownIn(t, next) === status)}
            selected={props.selected}
            active={active}
            next={next}
            onOpen={props.onOpen}
            onDrop={dropFor(status, props.board, (id) => pick.mutate(id))}
          />
        ))}
      </div>
    </>
  );
}

function BoardBody({ project }: { project: string }) {
  const [selected, setSelected] = useState<string | null>(null);
  const close = useCallback(() => setSelected(null), []);
  const board = useQuery({
    queryKey: ["board", project],
    queryFn: () => getJson<Board>(`/api/projects/${encodeURIComponent(project)}/board`),
  });
  if (board.isPending) return <Loading label="Loading board" />;
  if (board.isError) return <ErrorNote message={board.error.message} onRetry={() => void board.refetch()} />;
  return (
    <>
      <Columns project={project} board={board.data} selected={selected} onOpen={setSelected} />
      {selected !== null && (
        <TicketView project={project} id={selected} next={board.data.next ?? null} onClose={close} />
      )}
    </>
  );
}

/** Every ticket of one project, from all its requirement documents, in one column per status (REQ-40).
 * Clicking a ticket opens its details beside the board. Dragging a ready todo ticket onto Planned (or Plan next in
 * its details) makes the runner plan it next; it shows in Planned until then. Dragging it back to todo clears the pick. */
export function BoardPage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Board}
        title="Board"
        description="Every ticket of this project, by status. Drag a todo ticket onto planned to plan it next."
      />
      <ProjectGate>{(project) => <BoardBody project={project} />}</ProjectGate>
    </>
  );
}
