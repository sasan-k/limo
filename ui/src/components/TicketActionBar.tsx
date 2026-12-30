import {
  Activity,
  Bug,
  Hammer,
  ListStart,
  RefreshCw,
  RotateCcw,
  ScrollText,
  Undo2,
  Wrench,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import { useQueue } from "@/api/board";
import { useReplan } from "@/api/replan";
import type { TicketDetail } from "@/api/types";
import { ActionMenu, type MenuAction } from "@/components/ActionMenu";
import { mrOutcome, useCheckMr } from "@/components/CheckMrButton";
import { activityRun, RunActivityPanel } from "@/components/RunActivity";
import { startBuildState, useStartBuild } from "@/components/StartBuildButton";
import { TicketFeedback } from "@/components/TicketFeedback";
import { TroubleshootPanel } from "@/components/TroubleshootPanel";
import { SummaryCard, useTicketSummary } from "@/components/TicketSummary";

type Panel = "build" | "activity" | "troubleshoot";
type Props = { project: string; queued: boolean; detail: TicketDetail };
type Part = { actions: MenuAction[]; notes: string[] };

const errors = (...es: Array<Error | null>) => es.filter((e) => e !== null).map((e) => e.message);

/** Queue a todo ticket for planning, or take it back. */
function useQueueAction({ project, queued, detail }: Props): Part {
  const queue = useQueue(project);
  const id = detail.ticket.id;
  if (detail.ticket.status !== "todo") return { actions: [], notes: [] };
  const action: MenuAction = {
    label: queued ? "Back to todo" : "Queue to plan",
    icon: queued ? Undo2 : ListStart,
    disabled: queue.isPending,
    onSelect: () => queue.mutate({ id, queued: !queued }),
  };
  return { actions: [action], notes: errors(queue.error) };
}

/** Plan a ticket that was sent back to Plan again, now. */
function useReplanAction({ project, detail }: Props): Part {
  const replan = useReplan(project, detail.ticket.id);
  const running = detail.runs.some((r) => r.status === "queued" || r.status === "running");
  if (!detail.replan || running) return { actions: [], notes: [] };
  const waiting = detail.waiting_on;
  const action: MenuAction = {
    label: "Re-plan now",
    icon: RotateCcw,
    disabled: replan.isPending || waiting.length > 0,
    hint: waiting.length > 0 ? `Waits for ${waiting.join(", ")}` : undefined,
    onSelect: () => replan.mutate(),
  };
  const notes = errors(replan.error);
  if (replan.data?.reason === "run_active") notes.push("Plans again once an agent slot frees.");
  return { actions: [action], notes };
}

/** Start a planned ticket's build now, beside the runner's own ticket. */
function useStartAction({ project, detail }: Props): Part {
  const start = useStartBuild(project, detail.ticket.id);
  const state = detail.ticket.mr?.state === "open" ? null : startBuildState(detail);
  const notes = errors(start.error);
  if (start.data?.reason === "run_active") notes.push("Starts once a run slot frees.");
  if (state === "started")
    notes.push("Started by you: it builds outside the active ticket limit until done.");
  if (state !== "offer") return { actions: [], notes };
  const waiting = detail.waiting_on;
  const action: MenuAction = {
    label: "Start build",
    icon: Hammer,
    disabled: start.isPending || waiting.length > 0,
    hint: waiting.length > 0 ? `Waits for ${waiting.join(", ")}` : undefined,
    onSelect: () => start.mutate(),
  };
  return { actions: [action], notes };
}

/** Check its MR now, and say what that found. */
function useMrAction({ project, detail }: Props): Part {
  const check = useCheckMr(project);
  if (detail.ticket.mr?.state !== "open") return { actions: [], notes: [] };
  const notes = check.data ? [mrOutcome(check.data, detail.ticket.id)] : [];
  if (check.isPending) notes.push("Checking the MR…");
  const action = {
    label: "Check MR",
    icon: RefreshCw,
    disabled: check.isPending,
    onSelect: () => check.mutate(),
  };
  return { actions: [action], notes: [...notes, ...errors(check.error)] };
}

/** The two that open a box under the overview: Fix on MR and the run activity. */
function panelActions(detail: TicketDetail, toggle: (p: Panel) => () => void): MenuAction[] {
  const { ticket } = detail;
  const actions: MenuAction[] = [];
  const live = ticket.status !== "done" && ticket.status !== "abandoned";
  if (live && ticket.mr?.state === "open")
    actions.push({ label: "Fix on MR…", icon: Wrench, onSelect: toggle("build") });
  const activity = activityRun(detail.runs);
  if (activity.run)
    actions.push({
      label: activity.live ? "What is it doing?" : "What happened?",
      icon: Activity,
      onSelect: toggle("activity"),
    });
  actions.push({ label: "Troubleshoot", icon: Bug, onSelect: toggle("troubleshoot") });
  return actions;
}

function Below(props: { notes: string[]; panel: Panel | null; project: string; detail: TicketDetail }) {
  const activity = activityRun(props.detail.runs);
  return (
    <>
      {props.notes.length > 0 && (
        <p data-testid="action-notes" className="text-muted-foreground text-sm">
          {props.notes.join(" · ")}
        </p>
      )}
      {props.panel === "build" && (
        <div className="rounded-xl border border-border p-3">
          <TicketFeedback project={props.project} id={props.detail.ticket.id} />
        </div>
      )}
      {props.panel === "troubleshoot" && (
        <TroubleshootPanel project={props.project} ticket={props.detail.ticket.id} />
      )}
      {props.panel === "activity" && activity.run && (
        <RunActivityPanel run={activity.run} live={activity.live} />
      )}
    </>
  );
}

/** Every action on the ticket, for a ⋯ menu beside its title (`menu`), and what they open or report, for
 * under the overview (`below`): results and errors, the Fix on MR box, the run activity, the summary. */
export function useTicketActions(props: Props): { menu: ReactNode; below: ReactNode } {
  const [panel, setPanel] = useState<Panel | null>(null);
  const summary = useTicketSummary(props.project, props.detail.ticket.id);
  const parts = [useReplanAction(props), useQueueAction(props), useStartAction(props), useMrAction(props)];
  const toggle = (p: Panel) => () => setPanel((cur) => (cur === p ? null : p));
  const summarize: MenuAction = {
    label: summary.latest.data ? "Summarize again" : "Summarize",
    icon: ScrollText,
    disabled: summary.run.isPending,
    onSelect: () => summary.run.mutate(),
  };
  const actions = [...parts.flatMap((p) => p.actions), ...panelActions(props.detail, toggle), summarize];
  const notes = parts.flatMap((p) => p.notes);
  if (summary.run.isPending) notes.push("Summarizing…");
  const below = (
    <>
      <Below notes={notes} panel={panel} project={props.project} detail={props.detail} />
      <SummaryCard summary={summary} />
    </>
  );
  return { menu: <ActionMenu label="Ticket actions" actions={actions} />, below };
}
