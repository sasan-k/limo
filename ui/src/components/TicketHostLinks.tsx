import { CircleDot, ExternalLink, GitMerge, GitPullRequest } from "lucide-react";

import type { TicketDetail } from "@/api/types";
import { autoMergeText } from "@/components/TicketCard";
import { cn } from "@/lib/utils";

/** The ticket's issue on the repo host, opened in a new tab. */
function IssueLink({ issue }: { issue: NonNullable<TicketDetail["ticket"]["issue"]> }) {
  return (
    <a
      href={issue.url}
      target="_blank"
      rel="noopener noreferrer"
      data-field="issue"
      className="text-muted-foreground flex items-center gap-1 text-xs font-medium hover:underline"
    >
      <CircleDot aria-hidden className="size-3.5" />
      Issue #{issue.number}
      <ExternalLink aria-hidden className="size-3" />
    </a>
  );
}

/** Its issue and PR/MR on the repo host, each when there is one. */
export function HostLinks({ ticket }: { ticket: TicketDetail["ticket"] }) {
  return (
    <>
      {ticket.issue && <IssueLink issue={ticket.issue} />}
      {ticket.mr && <MrLink mr={ticket.mr} />}
    </>
  );
}

/** The ticket's PR/MR on the repo host, opened in a new tab. */
function MrLink({ mr }: { mr: NonNullable<TicketDetail["ticket"]["mr"]> }) {
  return (
    <a
      href={mr.url}
      target="_blank"
      rel="noopener noreferrer"
      data-field="mr"
      className="text-tone-progress-fg flex items-center gap-1 text-xs font-medium hover:underline"
    >
      <GitPullRequest aria-hidden className="size-3.5" />
      {mr.kind} #{mr.number} · {mr.state === "open" && mr.approved ? "approved" : mr.state}
      <ExternalLink aria-hidden className="size-3" />
    </a>
  );
}

/** The ticket's title, with what auto-merge is doing for its open PR/MR under it. */
export function Heading({ ticket }: { ticket: TicketDetail["ticket"] }) {
  return (
    <>
      <h2 className="text-lg font-semibold">{ticket.title}</h2>
      {ticket.mr && <AutoMergeNote mr={ticket.mr} />}
    </>
  );
}

/** What auto-merge is doing for the open PR/MR; a refusal shows the host's reason. */
function AutoMergeNote({ mr }: { mr: NonNullable<TicketDetail["ticket"]["mr"]> }) {
  if (mr.state !== "open") return null;
  const refused = mr.auto_merge === "refused";
  return (
    <p
      data-field="auto-merge"
      className={cn(
        "flex items-start gap-1.5 text-xs",
        refused ? "text-tone-warning-fg" : "text-muted-foreground",
      )}
    >
      <GitMerge aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      <span className="break-words">{autoMergeText(mr)}</span>
    </p>
  );
}
