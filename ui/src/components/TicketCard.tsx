import { CircleAlert, Clock, Coins, FolderGit2, Hand, Link2, ListStart, LoaderCircle } from "lucide-react";

import type { DragEvent } from "react";

import { TICKET_DRAG } from "@/api/board";

import type { BoardTicket } from "@/api/types";
import { AutoMergeChip, isApproved, IssueChip, MrChip } from "@/components/TicketChips";
import { MovedBack } from "@/components/TicketMoves";
import { HUE_SOFT, HUE_TEXT, PAGE_HUE, requirementHue } from "@/lib/hues";
import { statusLook, TONE_SURFACE, TONE_TEXT } from "@/lib/status";
import { formatUsd } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Where the ticket sits: the repo its plan picked (multi-repo projects), the ticket it is a part of and the
 * tickets it depends on. Each piece wraps as a whole, never mid-phrase. */
function ContextLine({ ticket }: { ticket: BoardTicket }) {
  const ids = ticket.depends_on;
  if (!ticket.repo && !ticket.part_of && ids.length === 0) return null;
  return (
    <span className="text-muted-foreground flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
      {ticket.repo && (
        <span
          data-field="repo"
          title="repo this ticket changes"
          className="bg-background/70 text-foreground flex items-center gap-1 rounded-md px-1.5 font-mono leading-5 whitespace-nowrap"
        >
          <FolderGit2 aria-hidden className="size-3" />
          {ticket.repo}
        </span>
      )}
      {ticket.part_of && (
        <span data-field="part-of" className="whitespace-nowrap">
          part of {ticket.part_of}
        </span>
      )}
      {ids.length > 0 && (
        <span data-field="depends-on" className="flex items-center gap-1 whitespace-nowrap">
          <Link2 aria-hidden className="size-3.5 shrink-0" />
          <span>depends on {ids.join(", ")}</span>
        </span>
      )}
    </span>
  );
}

/** Status icon + id on the left, the requirement chip in its hue on the right. */
function IdLine({ ticket }: { ticket: BoardTicket }) {
  const { tone, icon: Icon, spin } = statusLook("ticket", ticket.status);
  return (
    <span className="flex items-start justify-between gap-2 font-mono text-xs">
      <span className="flex shrink-0 items-center gap-1.5 leading-5 font-medium whitespace-nowrap">
        <Icon
          aria-hidden
          className={cn("size-3.5 shrink-0", TONE_TEXT[tone], spin && "motion-safe:animate-spin")}
        />
        {ticket.id}
      </span>
      <span className="flex flex-wrap items-center justify-end gap-1 font-sans">
        {ticket.mr && <AutoMergeChip mr={ticket.mr} />}
        <span
          data-field="requirement"
          className={cn(
            "rounded-md px-1.5 font-mono leading-5",
            HUE_SOFT[requirementHue(ticket.requirement)],
          )}
        >
          {ticket.requirement}
        </span>
      </span>
    </span>
  );
}

function CostChip({ cost }: { cost: string }) {
  return (
    <span
      data-field="cost"
      title="spent on this ticket"
      className="bg-background/70 flex items-center gap-1 rounded-md px-1.5 font-mono text-xs leading-5 font-medium whitespace-nowrap tabular-nums"
    >
      <Coins aria-hidden className={cn("size-3", HUE_TEXT[PAGE_HUE.Cost!])} />
      {formatUsd(cost)}
    </span>
  );
}

/** Its issue and PR/MR on the left, the spend so far on the right (each only when there is one). */
function FootLine({ ticket, cost }: { ticket: BoardTicket; cost?: string }) {
  const { mr, issue } = ticket;
  const spent = cost !== undefined && Number(cost) > 0;
  if (!spent && !mr && !issue) return null;
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      {issue && <IssueChip issue={issue} />}
      {mr && <MrChip mr={mr} />}
      {spent && (
        <span className="ml-auto">
          <CostChip cost={cost} />
        </span>
      )}
    </span>
  );
}

/** Badge on a todo ticket queued for the runner to plan. */
function QueuedBadge() {
  return (
    <span className="text-tone-progress-fg flex items-center gap-1 text-xs font-semibold">
      <ListStart aria-hidden className="size-3.5" />
      queued to plan
    </span>
  );
}

/** What is happening to a ticket right now. */
export type Activity = { kind: "working" | "stuck" | "waiting" | "next"; label: string };

const ACTIVITY_LOOK = {
  working: { icon: LoaderCircle, text: "text-tone-progress-fg", spin: true },
  stuck: { icon: CircleAlert, text: "text-tone-danger-fg", spin: false },
  waiting: { icon: Hand, text: "text-tone-warning-fg", spin: false },
  next: { icon: Clock, text: "text-muted-foreground", spin: false },
} as const;

function ActivityLine({ activity }: { activity: Activity }) {
  const look = ACTIVITY_LOOK[activity.kind];
  const Icon = look.icon;
  return (
    <span data-field="activity" className={cn("flex items-center gap-1 text-xs font-semibold", look.text)}>
      <Icon aria-hidden className={cn("size-3.5", look.spin && "motion-safe:animate-spin")} />
      {activity.label}
    </span>
  );
}

function startDrag(e: DragEvent, id: string): void {
  e.dataTransfer.setData(TICKET_DRAG, id);
  e.dataTransfer.effectAllowed = "move";
}

/** One ticket on the board: status icon, id, its requirement document (in that document's hue),
 * title, the tickets it depends on (REQ-40) and what it has cost so far. It says what is happening to it now and glows while an agent works on it. Clicking opens its details.
 * A todo ticket can be dragged onto Planned to queue it for planning. */
export function TicketCard(props: {
  ticket: BoardTicket;
  selected: boolean;
  activity?: Activity;
  queued?: boolean;
  cost?: string;
  onOpen: () => void;
}) {
  const { ticket } = props;
  const tone = isApproved(ticket) ? "success" : statusLook("ticket", ticket.status).tone;
  const draggable = ticket.status === "todo";
  const active = props.activity?.kind === "working";
  return (
    <button
      type="button"
      data-testid={`ticket-${ticket.id}`}
      data-tone={tone}
      data-active={active ? "true" : undefined}
      data-queued={props.queued ? "true" : undefined}
      aria-pressed={props.selected}
      draggable={draggable}
      onDragStart={(e) => startDrag(e, ticket.id)}
      onClick={props.onOpen}
      className={cn(
        "text-card-foreground hover:border-ring focus-visible:ring-ring aria-pressed:border-ring aria-pressed:ring-ring flex flex-col gap-2 rounded-md border border-transparent p-3 shadow-2xs text-left outline-none focus-visible:ring-2 aria-pressed:ring-1",
        TONE_SURFACE[tone],
        active && "glow-active",
        draggable && "cursor-grab",
      )}
    >
      <IdLine ticket={ticket} />
      {props.activity ? <ActivityLine activity={props.activity} /> : props.queued && <QueuedBadge />}
      <span className="line-clamp-2 text-sm font-medium">{ticket.title}</span>
      <MovedBack ticket={ticket} />
      <ContextLine ticket={ticket} />
      <FootLine ticket={ticket} cost={props.cost} />
    </button>
  );
}
