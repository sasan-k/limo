import { CheckCheck, CircleDot, GitMerge, GitPullRequest } from "lucide-react";
import type { ReactNode } from "react";

import type { BoardTicket } from "@/api/types";
import { cn } from "@/lib/utils";

type Mr = NonNullable<BoardTicket["mr"]>;

/** An open PR/MR the host reports approved (at the last check). */
export function isApproved(ticket: BoardTicket): boolean {
  return ticket.mr?.state === "open" && ticket.mr.approved;
}

/** What auto-merge is doing for a PR/MR, in words (details panel and the card chip's tooltip). */
export function autoMergeText(mr: Mr): string {
  switch (mr.auto_merge) {
    case "on":
      return "auto-merge on: the host merges it once its pipeline and approvals pass";
    case "off":
      return "auto-merge off for this repo (Settings › repo › Auto-merge)";
    case "waiting":
      return "auto-merge waits for the tickets it depends on";
    case "refused":
      return `the host refused auto-merge; Limo tries again on each check: ${mr.auto_merge_error}`;
    default:
      return "auto-merge not checked yet";
  }
}
type Issue = NonNullable<BoardTicket["issue"]>;

const MR_LOOK: Record<string, string> = {
  open: "bg-tone-progress-bg text-tone-progress-fg",
  merged: "bg-hue-1-bg text-hue-1-fg",
  closed: "bg-muted text-muted-foreground",
};

/** A chip that opens a host page in a new tab, not the ticket details. (The card is a button, which cannot
 * hold a real link; the details panel has the full links.) */
function HostChip(props: {
  url: string;
  field: string;
  title: string;
  label?: string;
  look: string;
  children: ReactNode;
}) {
  const open = (e: { stopPropagation: () => void }) => {
    e.stopPropagation();
    window.open(props.url, "_blank", "noopener,noreferrer");
  };
  return (
    <span
      role="link"
      aria-label={props.label}
      data-field={props.field}
      title={props.title}
      onClick={open}
      onKeyDown={(e) => e.key === "Enter" && open(e)}
      className={cn(
        "flex items-center gap-1 rounded-md px-1.5 font-mono text-xs leading-5 font-medium whitespace-nowrap hover:underline",
        props.look,
      )}
    >
      {props.children}
    </span>
  );
}

/** The ticket's PR/MR as a chip tinted by its state: the icon says what it is, so only its number shows; an
 * approved open one is green and says so. */
export function MrChip({ mr }: { mr: Mr }) {
  const approved = mr.state === "open" && mr.approved;
  const Icon = approved ? CheckCheck : GitPullRequest;
  return (
    <HostChip
      url={mr.url}
      field="mr"
      title={`Open ${mr.kind} #${mr.number} (${approved ? "approved" : mr.state})`}
      label={`${mr.kind} #${mr.number}${approved ? " approved" : ""}`}
      look={approved ? "bg-tone-success-solid text-white" : (MR_LOOK[mr.state] ?? MR_LOOK.closed!)}
    >
      <Icon aria-hidden className="size-3 shrink-0" />#{mr.number}
      {approved && " approved"}
    </HostChip>
  );
}

/** On an open PR/MR: a small chip when auto-merge is on, a warning chip when the host refused it. */
export function AutoMergeChip({ mr }: { mr: Mr }) {
  if (mr.state !== "open" || (mr.auto_merge !== "on" && mr.auto_merge !== "refused")) return null;
  const refused = mr.auto_merge === "refused";
  return (
    <span
      data-field="auto-merge"
      title={autoMergeText(mr)}
      className={cn(
        "flex items-center gap-1 rounded-md px-1.5 text-xs leading-5 font-medium whitespace-nowrap",
        refused ? "bg-tone-warning-bg text-tone-warning-fg" : "bg-background/70 text-muted-foreground",
      )}
    >
      <GitMerge aria-hidden className="size-3 shrink-0" />
      {refused ? "auto-merge refused" : "auto-merge"}
    </span>
  );
}

/** The ticket's issue on the repo host as a chip. */
export function IssueChip({ issue }: { issue: Issue }) {
  return (
    <HostChip url={issue.url} field="issue" title={`Open issue #${issue.number}`} look="bg-background/70">
      <CircleDot aria-hidden className="size-3 shrink-0" />#{issue.number}
    </HostChip>
  );
}
