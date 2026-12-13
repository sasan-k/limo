import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";

import { getJson } from "@/api/client";
import type { TicketDetail } from "@/api/types";
import { Fold } from "@/components/Fold";
import { ErrorNote, Loading } from "@/components/Notice";
import { TicketHistory } from "@/components/TicketMoves";
import { TicketApproval } from "@/components/TicketApproval";
import { TicketHold } from "@/components/TicketHold";
import { TicketSpend } from "@/components/TicketSpend";
import { Button } from "@/components/ui/button";
import { useTicketActions } from "@/components/TicketActionBar";
import { TicketOverview } from "@/components/TicketOverview";
import { TicketTurns } from "@/components/TicketTurns";

/** What the ticket waits on: a hold or escalation, or a stage result awaiting approval. */
function Waits({ project, detail }: { project: string; detail: TicketDetail }) {
  return (
    <>
      <TicketHold project={project} ticket={detail.ticket.id} />
      {detail.ticket.status === "awaiting_approval" && (
        <TicketApproval project={project} ticket={detail.ticket.id} />
      )}
    </>
  );
}

function Body({ project, detail }: { project: string; detail: TicketDetail }) {
  return (
    <>
      <TicketTurns project={project} detail={detail} />
      <div className="flex flex-col gap-3">
        {detail.runs.length > 0 && (
          <Fold label="cost by agent" title="Cost, tokens and tool calls">
            <TicketSpend runs={detail.runs} />
          </Fold>
        )}
        <Fold label="history" title="History">
          <TicketHistory moves={detail.moves} />
        </Fold>
      </div>
    </>
  );
}

/** A loaded ticket: its overview with the ⋯ actions menu beside the title, what waits on it, what an action
 * opened or reported, then its steps (each opens what belongs to it), cost and history. */
function Loaded(props: { project: string; detail: TicketDetail; queued: boolean; now: number }) {
  const { project, detail } = props;
  const actions = useTicketActions({ project, queued: props.queued, detail });
  return (
    <>
      <TicketOverview
        project={project}
        detail={detail}
        queued={props.queued}
        now={props.now}
        menu={actions.menu}
      />
      <Waits project={project} detail={detail} />
      {actions.below}
      <Body project={project} detail={detail} />
    </>
  );
}

/** The clock, ticking every 30 s (ages and quiet times on the overview). */
function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(t);
  }, []);
  return now;
}

function useEscape(onClose: () => void): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
}

/** Calls `onClose` on a press anywhere outside `ref` (a press on another ticket then opens that one). */
function useOutsidePress(ref: RefObject<HTMLElement | null>, onClose: () => void): void {
  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      const el = ref.current;
      if (el && e.target instanceof Node && !el.contains(e.target)) onClose();
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [ref, onClose]);
}

/** One ticket's details beside the board: state, cost and tokens (total, by kind, by agent), scenarios, plan and runs. Escape, Close or a press outside it dismisses it.
 * A todo ticket gets a Queue to plan button (`queued`: it is on the runner's queue). */
export function TicketView(props: { project: string; id: string; queued: boolean; onClose: () => void }) {
  const { project, id, onClose } = props;
  const detail = useQuery({
    queryKey: ["board", project, "ticket", id],
    queryFn: () =>
      getJson<TicketDetail>(
        `/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(id)}?docs=false`,
      ),
  });
  useEscape(onClose);
  const panel = useRef<HTMLElement>(null);
  useOutsidePress(panel, onClose);
  const d = detail.data;
  const now = useNow();
  return (
    <aside
      ref={panel}
      role="dialog"
      aria-label={`ticket ${id}`}
      className="bg-background fixed inset-y-0 right-0 z-10 flex w-full md:w-[60vw] flex-col gap-4 overflow-y-auto border-l border-border p-6 shadow-xl"
    >
      <Button
        size="icon"
        variant="ghost"
        aria-label="Close"
        title="Close"
        onClick={onClose}
        className="absolute top-3 right-3 z-10"
      >
        <X aria-hidden />
      </Button>
      {detail.isPending && <Loading label={`Loading ${id}`} />}
      {detail.isError && <ErrorNote message={detail.error.message} />}
      {d && <Loaded project={project} detail={d} queued={props.queued} now={now} />}
    </aside>
  );
}
