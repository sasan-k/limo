import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { Approval } from "@/api/types";
import { ApprovalPanel } from "@/components/ApprovalPanel";
import { ErrorNote, Loading } from "@/components/Notice";

/** A ticket awaiting approval: the attempt, the finished stage, its run log and report, and the decision (REQ-77). */
export function TicketApproval({ project, ticket }: { project: string; ticket: string }) {
  const approval = useQuery({
    queryKey: ["approval", project, ticket],
    queryFn: () =>
      getJson<Approval>(
        `/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(ticket)}/approval`,
      ),
  });
  let body;
  if (approval.isPending) body = <Loading label="Loading approval" />;
  else if (approval.isError) body = <ErrorNote message={approval.error.message} />;
  else
    body = (
      <>
        <p>{`Attempt ${approval.data.attempt}`}</p>
        <ApprovalPanel
          project={project}
          ticket={ticket}
          stage={approval.data.stage}
          runId={approval.data.run_id}
        />
      </>
    );
  return (
    <section
      aria-label="approval"
      className="bg-tone-warning-bg text-foreground flex flex-col gap-2 rounded-lg p-3 text-sm"
    >
      <h3 className="text-tone-warning-fg font-semibold">Awaiting your approval</h3>
      {body}
    </section>
  );
}
