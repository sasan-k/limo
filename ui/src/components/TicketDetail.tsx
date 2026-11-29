import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { Approval, BoardTicket } from "@/api/types";
import { ApprovalPanel } from "@/components/ApprovalPanel";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { statusLabel } from "@/lib/format";

/** A ticket's pending approval: its attempt, then the finished stage's panel. */
function PendingApproval({ project, feature, ticket }: { project: string; feature: string; ticket: string }) {
  const approval = useQuery({
    queryKey: ["approval", project, feature, ticket],
    queryFn: () =>
      getJson<Approval>(
        `/api/projects/${encodeURIComponent(project)}/features/${encodeURIComponent(feature)}/tickets/${encodeURIComponent(ticket)}/approval`,
      ),
  });
  if (approval.isPending) return <p className="text-muted-foreground">Loading approval…</p>;
  if (approval.isError) return <p className="text-destructive">{approval.error.message}</p>;
  const a = approval.data;
  return (
    <>
      <p>{`Attempt ${a.attempt}`}</p>
      <ApprovalPanel project={project} feature={feature} ticket={ticket} stage={a.stage} runId={a.run_id} />
    </>
  );
}

/** One ticket: title and status; awaiting approval also its finished stage, links and actions (REQ-77). */
export function TicketDetail({
  project,
  feature,
  ticket,
  onClose,
}: {
  project: string;
  feature: string;
  ticket: BoardTicket;
  onClose: () => void;
}) {
  return (
    <section aria-label={`ticket ${ticket.id}`}>
      <Card>
        <CardHeader>
          <div className="flex flex-col gap-1">
            <CardTitle>{ticket.id}</CardTitle>
            <CardDescription>{`${feature} · ${statusLabel(ticket.status)}`}</CardDescription>
          </div>
          <Button size="sm" variant="ghost" onClick={onClose}>
            Close
          </Button>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 text-sm">
          <p>{ticket.title}</p>
          {ticket.status === "awaiting_approval" && (
            <PendingApproval project={project} feature={feature} ticket={ticket.id} />
          )}
        </CardContent>
      </Card>
    </section>
  );
}
