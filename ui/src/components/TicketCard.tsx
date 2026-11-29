import { CircleAlert, Coins, Hand, Link2, ListStart, LoaderCircle } from "lucide-react";

import type { DragEvent } from "react";

import { TICKET_DRAG } from "@/api/board";

import type { BoardTicket } from "@/api/types";
import { HUE_SOFT, HUE_STRIPE, HUE_TEXT, PAGE_HUE, requirementHue } from "@/lib/hues";
import { statusLook, TONE_SURFACE, TONE_TEXT } from "@/lib/status";
import { formatUsd } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Status icon + id on the left, the requirement chip in its hue on the right. */
function IdLine({ ticket }: { ticket: BoardTicket }) {
  const { tone, icon: Icon, spin } = statusLook("ticket", ticket.status);
  return (
    <span className="flex items-center justify-between gap-2 font-mono text-xs">
      <span className="flex items-center gap-1.5 font-medium">
        <Icon
          aria-hidden
          className={cn("size-3.5 shrink-0", TONE_TEXT[tone], spin && "motion-safe:animate-spin")}
        />
        {ticket.id}
      </span>
      <span
        data-field="requirement"
        className={cn("rounded-md px-1.5 leading-5", HUE_SOFT[requirementHue(ticket.requirement)])}
      >
        {ticket.requirement}
      </span>
    </span>
  );
}

function DependsOn({ ids }: { ids: string[] }) {
  if (ids.length === 0) return <span />;
  return (
    <span className="text-muted-foreground flex items-center gap-1 text-xs">
      <Link2 aria-hidden className="size-3.5" />
      <span>depends on {ids.join(", ")}</span>
    </span>
  );
}

/** Dependencies on the left, what agents have spent on the ticket so far on the right (none before any spend). */
function FootLine({ ids, cost }: { ids: string[]; cost?: string }) {
  const spent = cost !== undefined && Number(cost) > 0;
  if (ids.length === 0 && !spent) return null;
  return (
    <span className="flex items-center justify-between gap-2">
      <DependsOn ids={ids} />
      {spent && (
        <span
          data-field="cost"
          title="spent on this ticket"
          className="bg-background/70 flex items-center gap-1 rounded-md px-1.5 font-mono text-xs leading-5 font-medium tabular-nums"
        >
          <Coins aria-hidden className={cn("size-3", HUE_TEXT[PAGE_HUE.Cost!])} />
          {formatUsd(cost)}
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
export type Activity = { kind: "working" | "stuck" | "waiting"; label: string };

const ACTIVITY_LOOK = {
  working: { icon: LoaderCircle, text: "text-tone-progress-fg", spin: true },
  stuck: { icon: CircleAlert, text: "text-tone-danger-fg", spin: false },
  waiting: { icon: Hand, text: "text-tone-warning-fg", spin: false },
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
 * title, the tickets it depends on (REQ-40) and what it has cost so far; a left stripe in the requirement's hue. It says what is happening to it now and glows while an agent works on it. Clicking opens its details.
 * A todo ticket can be dragged onto Planned to queue it for planning. */
const STRIPE = "border-l-4"; // left stripe in the requirement document's hue

export function TicketCard(props: {
  ticket: BoardTicket;
  selected: boolean;
  activity?: Activity;
  queued?: boolean;
  cost?: string;
  onOpen: () => void;
}) {
  const { ticket } = props;
  const { tone } = statusLook("ticket", ticket.status);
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
        STRIPE,
        HUE_STRIPE[requirementHue(ticket.requirement)],
        active && "glow-active",
        draggable && "cursor-grab",
      )}
    >
      <IdLine ticket={ticket} />
      {props.activity ? <ActivityLine activity={props.activity} /> : props.queued && <QueuedBadge />}
      <span className="line-clamp-2 text-sm font-medium">{ticket.title}</span>
      <FootLine ids={ticket.depends_on} cost={props.cost} />
    </button>
  );
}
