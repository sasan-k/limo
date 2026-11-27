import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import { useChosenProject } from "@/api/projects";
import type { Board } from "@/api/types";
import { Select } from "@/components/Select";
import { TicketCard } from "@/components/TicketCard";

function StatusColumns({ board }: { board: Board }) {
  return (
    <div className="grid auto-cols-[minmax(12rem,1fr)] grid-flow-col gap-3 overflow-x-auto">
      {board.statuses.map((status) => (
        <section key={status} aria-label={status} className="flex flex-col gap-2 rounded-lg bg-muted p-2">
          <h3 className="text-muted-foreground text-xs font-medium uppercase">{status}</h3>
          {board.tickets
            .filter((t) => t.status === status)
            .map((ticket) => (
              <TicketCard key={ticket.id} ticket={ticket} />
            ))}
        </section>
      ))}
    </div>
  );
}

/** Every ticket of one project, from all its requirement documents, in one column per status (REQ-40). */
export function BoardPage() {
  const { projects, names, project, setProject } = useChosenProject();
  const board = useQuery({
    queryKey: ["board", project],
    queryFn: () => getJson<Board>(`/api/projects/${encodeURIComponent(project ?? "")}/board`),
    enabled: project !== null,
  });
  if (projects.isPending) return <p className="text-muted-foreground">Loading projects…</p>;
  if (projects.isError) return <p className="text-destructive">Could not load projects.</p>;
  if (project === null) return <p className="text-muted-foreground">No projects yet.</p>;
  return (
    <div className="flex flex-col gap-4">
      <Select label="Project" value={project} options={names} onChange={setProject} />
      {board.isError && <p className="text-destructive">{board.error.message}</p>}
      {board.data && <StatusColumns board={board.data} />}
    </div>
  );
}
