import { useState } from "react";

import { useBoard } from "@/api/board";
import { useChosenProject } from "@/api/projects";
import type { Board, BoardTicket } from "@/api/types";
import { BoardFilterBar } from "@/components/BoardFilterBar";
import { Select } from "@/components/Select";
import { TicketCard } from "@/components/TicketCard";
import { TicketDetail } from "@/components/TicketDetail";
import { statusLabel } from "@/lib/format";
import { useBoardFilter } from "@/lib/boardFilter";

type Opened = { feature: string; id: string };

function findTicket(board: Board | undefined, open: Opened | null): BoardTicket | undefined {
  if (!board || !open) return undefined;
  return board.features.find((f) => f.name === open.feature)?.tickets.find((t) => t.id === open.id);
}

function FeatureBoard({ board, onOpen }: { board: Board; onOpen: (opened: Opened) => void }) {
  return (
    <>
      {board.features.map((feature) => (
        <section key={feature.name} aria-label={`feature ${feature.name}`} className="flex flex-col gap-3">
          <h2 className="font-semibold">{feature.name}</h2>
          <div className="grid auto-cols-[minmax(12rem,1fr)] grid-flow-col gap-3 overflow-x-auto">
            {board.statuses.map((status) => (
              <section
                key={status}
                aria-label={`${feature.name} ${statusLabel(status)}`}
                className="flex flex-col gap-2 rounded-lg bg-muted p-2"
              >
                <h3 className="text-muted-foreground text-xs font-medium uppercase">{statusLabel(status)}</h3>
                {feature.tickets
                  .filter((t) => t.status === status)
                  .map((ticket) => (
                    <TicketCard
                      key={ticket.id}
                      ticket={ticket}
                      onOpen={() => onOpen({ feature: feature.name, id: ticket.id })}
                    />
                  ))}
              </section>
            ))}
          </div>
        </section>
      ))}
    </>
  );
}

/** Tickets of every feature of one project, in one column per ticket status (REQ-40); a ticket's Details opens its detail (REQ-77, REQ-83); filtered by requirement and text, remembered and reset on project change (REQ-95, REQ-96). */
export function BoardPage() {
  const { projects, names, project, setProject } = useChosenProject();
  const { filter, setFilter, clear } = useBoardFilter(project);
  const [open, setOpen] = useState<Opened | null>(null);
  const board = useBoard(project, filter);
  if (projects.isPending) return <p className="text-muted-foreground">Loading projects…</p>;
  if (projects.isError) return <p className="text-destructive">Could not load projects.</p>;
  if (project === null) return <p className="text-muted-foreground">No projects yet.</p>;
  const selected = findTicket(board.data, open);
  return (
    <div className="flex flex-col gap-4">
      <Select label="Project" value={project} options={names} onChange={setProject} />
      <BoardFilterBar
        requirements={board.data?.requirements ?? []}
        filter={filter}
        onChange={setFilter}
        onClear={clear}
      />
      {board.isError && <p className="text-destructive">{board.error.message}</p>}
      {selected && open && (
        <TicketDetail
          project={project}
          feature={open.feature}
          ticket={selected}
          onClose={() => setOpen(null)}
        />
      )}
      {board.data && <FeatureBoard board={board.data} onOpen={setOpen} />}
    </div>
  );
}
