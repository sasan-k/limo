import { useState } from "react";

import type { RequirementDetail } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";
import { TicketView } from "@/components/TicketView";

/** Its tickets, archived ones too; one opens in the ticket panel (read, for review). */
export function RequirementTickets({ detail, project }: { detail: RequirementDetail; project: string }) {
  const [open, setOpen] = useState<string | null>(null);
  if (detail.tickets.length === 0) return null;
  return (
    <section aria-label="tickets" className="flex flex-col gap-2">
      <h3 className="text-hue-4-fg text-sm font-semibold">Tickets</h3>
      <ul className="flex flex-col rounded-md border border-border">
        {detail.tickets.map((t) => (
          <li key={t.id} className="border-b border-border last:border-b-0">
            <button
              type="button"
              className="hover:bg-muted flex w-full items-center gap-3 px-3 py-2 text-left text-sm"
              onClick={() => setOpen(t.id)}
            >
              <span className="text-muted-foreground font-mono text-xs">{t.id}</span>
              <span className="min-w-0 flex-1 truncate">{t.title}</span>
              <StatusBadge kind="ticket" status={t.status} />
            </button>
          </li>
        ))}
      </ul>
      {open !== null && (
        <TicketView project={project} id={open} queued={false} onClose={() => setOpen(null)} />
      )}
    </section>
  );
}
