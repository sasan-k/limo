import { useQuery } from "@tanstack/react-query";
import { useCallback, useState, type DragEvent, type ReactNode } from "react";

import { TICKET_DRAG, useBoard, useQueue } from "@/api/board";
import { getJson } from "@/api/client";
import type { AgentCard, Board, BoardTicket, CostTotals, InboxItem, RecentRun } from "@/api/types";
import { BoardFilterBar } from "@/components/BoardFilterBar";
import { ErrorNote, Loading } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { PlanButton } from "@/components/PlanButton";
import { ProjectGate } from "@/components/ProjectGate";
import { SyncIssuesButton } from "@/components/SyncIssuesButton";
import { TicketCard, type Activity } from "@/components/TicketCard";
import { TicketView } from "@/components/TicketView";
import { useBoardFilter } from "@/lib/boardFilter";
import { PAGE_ICON } from "@/lib/icons";
import { boardStages, stageLook, stageOf, type Stage } from "@/lib/stages";
import { TONE_BADGE, TONE_SOLID } from "@/lib/status";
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

function ColumnHeader({ stage, count }: { stage: Stage; count: number }) {
  const { tone } = stageLook(stage);
  return (
    <h2 className="flex items-center gap-2 px-1 pt-1 text-sm font-semibold">
      <span aria-hidden className={cn("size-2 rounded-full", TONE_SOLID[tone])} />
      {stage.label}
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
  stage: Stage;
  tickets: BoardTicket[];
  selected: string | null;
  activity: ReadonlyMap<string, Activity>;
  queued: ReadonlySet<string>;
  costs: Readonly<Record<string, string>>;
  onOpen: (id: string) => void;
  onDrop?: (id: string) => void;
  action?: ReactNode;
}) {
  const { over, handlers } = useDropTarget(props.onDrop);
  return (
    <section
      aria-label={props.stage.label}
      data-drop-over={over ? "true" : undefined}
      className={cn(
        "bg-muted flex w-64 shrink-0 flex-col gap-2 rounded-lg p-2.5 outline-2 outline-transparent outline-dashed",
        over && "outline-ring",
      )}
      {...handlers}
    >
      <ColumnHeader stage={props.stage} count={props.tickets.length} />
      {props.action}
      {props.tickets.map((ticket) => (
        <TicketCard
          key={ticket.id}
          ticket={ticket}
          selected={ticket.id === props.selected}
          activity={props.activity.get(ticket.id)}
          queued={props.queued.has(ticket.id)}
          cost={props.costs[ticket.id]}
          onOpen={() => props.onOpen(ticket.id)}
        />
      ))}
    </section>
  );
}

/** The stage column a ticket shows in: a todo ticket is planning once queued or while its plan runs. */
function shownIn(ticket: BoardTicket, queued: ReadonlySet<string>, activity: ReadonlyMap<string, Activity>) {
  const working = activity.get(ticket.id)?.kind === "working";
  return stageOf(ticket, queued.has(ticket.id) || working, working);
}

/** Drop handlers per column: Planning queues a ticket for planning, todo takes it off the queue. */
function dropFor(stage: string, queued: ReadonlySet<string>, set: (id: string, queued: boolean) => void) {
  if (stage === "planning") return (id: string) => set(id, true);
  if (stage === "todo")
    return (id: string) => {
      if (queued.has(id)) set(id, false);
    };
  return undefined;
}

const DOING: Record<string, string> = {
  plan: "planning",
  build: "building",
  verify: "verifying",
  close: "closing",
  resolver: "resolving",
  qa: "trying it out",
  docs: "updating the user guide",
};

/** An agent working on a ticket, or stuck on it. */
function agentActivity(card: AgentCard): Activity {
  const doing = DOING[card.agent] ?? card.agent;
  return card.state === "active"
    ? { kind: "working", label: `${doing}…` }
    : { kind: "stuck", label: `stuck ${doing}` };
}

/** Every ticket of the project with a run under way. An agent card shows only that agent's latest run, so
 * with two builds at once the older ticket would look idle and drop back to planning. */
function useRunningTickets(project: string): [string, Activity][] {
  const runs = useQuery({
    queryKey: ["agent-runs"],
    queryFn: () => getJson<RecentRun[]>("/api/agent-runs?limit=100"),
  });
  return (Array.isArray(runs.data) ? runs.data : [])
    .filter((r) => r.project === project && r.ticket && (r.status === "running" || r.status === "queued"))
    .map((r) => [r.ticket!, { kind: "working", label: `${DOING[r.agent] ?? r.agent}…` }]);
}

/** What is happening to each ticket of the project right now: an agent working on it, an agent stuck on it,
 * or a hold waiting for a human in the inbox. An agent beats a hold. */
function useTicketActivity(project: string): ReadonlyMap<string, Activity> {
  const agents = useQuery({
    queryKey: ["agent-cards"],
    queryFn: () => getJson<AgentCard[]>("/api/agent-cards"),
  });
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  const running = useRunningTickets(project);
  const holds = (Array.isArray(inbox.data) ? inbox.data : []).filter(
    (i) => i.project === project && i.ticket,
  );
  const busy = (agents.data ?? []).filter((a) => a.project === project && a.ticket && a.state !== "idle");
  return new Map<string, Activity>([
    ...holds.map((i): [string, Activity] => [i.ticket!, { kind: "waiting", label: "waiting for you" }]),
    ...busy.map((a): [string, Activity] => [a.ticket!, agentActivity(a)]),
    ...running,
  ]);
}

/** Tickets the batch plan run covers show as planning (or waiting to plan, while the run waits for a slot). */
function withBatch(activity: ReadonlyMap<string, Activity>, batch: Board["batch"]) {
  if (!batch) return activity;
  const label = batch.status === "running" ? "planning…" : "waiting to plan";
  return new Map<string, Activity>([
    ...batch.tickets.map((id): [string, Activity] => [id, { kind: "working", label }]),
    ...activity,
  ]);
}

/** Planned tickets whose build has not started: waiting for a dependency, or for a free run slot. */
function withWaiting(activity: ReadonlyMap<string, Activity>, tickets: BoardTicket[]) {
  const done = new Set(tickets.filter((t) => t.status === "done").map((t) => t.id));
  const waiting = tickets.filter((t) => t.status === "planned" && t.build_tries === 0);
  return new Map<string, Activity>([
    ...waiting.map((t): [string, Activity] => {
      const deps = t.depends_on.filter((d) => !done.has(d) && d !== t.part_of);
      const label = deps.length
        ? `planned · waiting for ${deps.join(", ")}`
        : "planned · waiting for a run slot";
      return [t.id, { kind: "next", label }];
    }),
    ...activity,
  ]);
}

/** Every ticket's activity line: agents, holds, the batch plan, and planned tickets waiting to build. */
function useBoardActivity(project: string, board: Board) {
  return withWaiting(withBatch(useTicketActivity(project), board.batch), board.tickets);
}

function Columns(props: {
  project: string;
  board: Board;
  selected: string | null;
  onOpen: (id: string) => void;
}) {
  const activity = useBoardActivity(props.project, props.board);
  const queue = useQueue(props.project);
  const costs = useQuery({
    queryKey: ["costs", props.project],
    queryFn: () => getJson<CostTotals>(`/api/projects/${encodeURIComponent(props.project)}/costs`),
  });
  const { statuses, tickets } = props.board;
  const queued = new Set(props.board.queued);
  const shown = new Map(tickets.map((t) => [t.id, shownIn(t, queued, activity)]));
  const toPlan = tickets.filter((t) => queued.has(t.id) && t.status === "todo").length;
  const plan = <PlanButton project={props.project} count={toPlan} batch={props.board.batch} />;
  return (
    <>
      {queue.isError && <ErrorNote message={queue.error.message} />}
      <div className="flex gap-3 overflow-x-auto pb-2">
        {boardStages(statuses).map((stage) => (
          <Column
            key={stage.id}
            stage={stage}
            tickets={tickets.filter((t) => shown.get(t.id) === stage.id)}
            selected={props.selected}
            activity={activity}
            queued={queued}
            costs={costs.data?.per_ticket ?? {}}
            onOpen={props.onOpen}
            onDrop={dropFor(stage.id, queued, (id, q) => queue.mutate({ id, queued: q }))}
            action={stage.id === "planning" ? plan : undefined}
          />
        ))}
      </div>
    </>
  );
}

function BoardBody({ project }: { project: string }) {
  const [selected, setSelected] = useState<string | null>(null);
  const close = useCallback(() => setSelected(null), []);
  const { filter, setFilter, clear } = useBoardFilter(project);
  const board = useBoard(project, filter);
  const bar = (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <BoardFilterBar
        requirements={board.data?.requirements ?? []}
        filter={filter}
        onChange={setFilter}
        onClear={clear}
      />
      <SyncIssuesButton project={project} />
    </div>
  );
  if (board.isPending) return <Loading label="Loading board" />;
  if (board.isError)
    return (
      <>
        {bar}
        <ErrorNote message={board.error.message} onRetry={() => void board.refetch()} />
      </>
    );
  return (
    <>
      {bar}
      <Columns project={project} board={board.data} selected={selected} onOpen={setSelected} />
      {selected !== null && (
        <TicketView
          project={project}
          id={selected}
          queued={board.data.queued.includes(selected)}
          onClose={close}
        />
      )}
    </>
  );
}

/** Every ticket of one project, from all its requirement documents, in one column per status (REQ-40).
 * Clicking a ticket opens its details beside the board. Filtered by requirement and text, remembered per browser
 * and reset when the project changes (REQ-95, REQ-96). Columns are stages: a ticket sits in the stage it is in now (planned → building until build
 * finishes) and moves on as each stage ends. Dragging a todo ticket onto Planning (or Queue to plan in
 * its details) queues it; Plan on that column plans every queued ticket in one run, and the runner builds each planned
 * ticket once its dependencies are done. Dragging it back to todo dequeues it. */
export function BoardPage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Board}
        title="Board"
        description="Every ticket of this project, by stage: each column is the stage a ticket is in now. Drag related todo tickets onto planning, then press Plan to plan them in one run; planned tickets build on their own once their dependencies are done and a run slot is free."
      />
      <ProjectGate>{(project) => <BoardBody project={project} />}</ProjectGate>
    </>
  );
}
