import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";

import { getJson } from "@/api/client";
import type { TicketDetail, TicketDocs } from "@/api/types";
import { BuildModelPicker } from "@/components/BuildModelPicker";
import { ErrorNote, Loading } from "@/components/Notice";
import { RichText } from "@/components/RichText";
import { TicketMergeLog } from "@/components/TicketMergeLog";
import { TicketHistory } from "@/components/TicketMoves";
import { TicketApproval } from "@/components/TicketApproval";
import { TicketHold } from "@/components/TicketHold";
import { TicketSpend } from "@/components/TicketSpend";
import { Button } from "@/components/ui/button";
import { HUE_SOFT, requirementHue } from "@/lib/hues";
import { cn } from "@/lib/utils";
import { Tabs } from "@/components/Tabs";
import type { Tab } from "@/components/Tabs";
import { useTicketActions } from "@/components/TicketActionBar";
import { TicketOverview } from "@/components/TicketOverview";
import { TicketTurns } from "@/components/TicketTurns";

function Chip({ children, className }: { children: string; className: string }) {
  return <span className={cn("rounded-md px-1.5 font-mono text-xs leading-5", className)}>{children}</span>;
}

/** Requirement in its hue, scope, dependencies and the build model. */
function Facts({ project, detail }: { project: string; detail: TicketDetail }) {
  const { ticket } = detail;
  return (
    <dl className="grid grid-cols-[max-content_1fr] items-center gap-x-4 gap-y-1.5 text-sm">
      <dt className="text-muted-foreground">Requirement</dt>
      <dd>
        <Chip className={HUE_SOFT[requirementHue(ticket.requirement)]}>{ticket.requirement}</Chip>
      </dd>
      <dt className="text-muted-foreground">Scope</dt>
      <dd className="flex flex-wrap gap-1">
        {ticket.scope.length === 0
          ? "—"
          : ticket.scope.map((s) => (
              <Chip key={s} className="bg-muted">
                {s}
              </Chip>
            ))}
      </dd>
      <dt className="text-muted-foreground">Depends on</dt>
      <dd className="font-mono text-xs">{ticket.depends_on.join(", ") || "—"}</dd>
      {detail.build_model && (
        <>
          <dt className="text-muted-foreground">Build model</dt>
          <dd>
            <BuildModelPicker project={project} ticket={ticket.id} value={detail.build_model} />
          </dd>
        </>
      )}
    </dl>
  );
}

function useDocs(project: string, id: string) {
  return useQuery({
    queryKey: ["board", project, "ticket", id, "docs"],
    queryFn: () =>
      getJson<TicketDocs>(
        `/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(id)}/docs`,
      ),
  });
}

/** One of the ticket's long texts, fetched when its fold first opens. */
type DocPick = "spec" | "scenarios" | "plan";

function DocBody(props: { project: string; id: string; pick: DocPick }) {
  const docs = useDocs(props.project, props.id);
  if (docs.isPending) return <Loading label="Loading" />;
  if (docs.isError) return <ErrorNote message={docs.error.message} />;
  const d = docs.data;
  if (props.pick === "spec")
    return d.spec ? (
      <RichText text={d.spec} className="bg-muted overflow-auto rounded-md p-3 text-xs" />
    ) : (
      <p className="text-muted-foreground text-sm">No spec.</p>
    );
  if (props.pick === "plan")
    return d.plan === null ? (
      <p className="text-muted-foreground text-sm">Not planned yet.</p>
    ) : (
      <RichText text={d.plan} className="bg-muted max-h-[32rem] overflow-auto rounded-md p-3 text-xs" />
    );
  if (d.scenarios.length === 0) return <p className="text-muted-foreground text-sm">None found.</p>;
  return (
    <>
      {d.scenarios.map((sc) => (
        <RichText key={sc.id} text={sc.text} className="bg-muted overflow-auto rounded-md p-3 text-xs" />
      ))}
    </>
  );
}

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

/** Spec's plain-words brief: what the ticket changes and what one sees after, with examples; the first lines
 * show, Show all opens the rest. */
function Brief({ brief }: { brief: string | null | undefined }) {
  const [all, setAll] = useState(false);
  if (!brief) return null;
  return (
    <section aria-label="what this ticket changes" className="flex flex-col gap-1">
      <div className={cn("relative overflow-hidden", !all && "max-h-28")}>
        <RichText text={brief} className="text-sm leading-relaxed" />
        {!all && (
          <span
            aria-hidden
            className="from-background pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-linear-to-t"
          />
        )}
      </div>
      <button
        type="button"
        className="text-muted-foreground hover:text-foreground w-fit text-xs"
        onClick={() => setAll((a) => !a)}
      >
        {all ? "Show less" : "Show all"}
      </button>
    </section>
  );
}

function Body({ project, detail }: { project: string; detail: TicketDetail }) {
  return (
    <>
      <TicketTurns project={project} detail={detail} />
      <Brief brief={detail.brief} />
      <TicketTabs project={project} detail={detail} />
    </>
  );
}

/** Spec, scenarios, plan, cost, merge log, history and details, one at a time under a row of tabs; the
 * docs load when their tab opens. Cost and merge log only once there is something in them. */
function TicketTabs({ project, detail }: { project: string; detail: TicketDetail }) {
  const id = detail.ticket.id;
  const doc = (pick: DocPick) => () => <DocBody project={project} id={id} pick={pick} />;
  const tabs: (Tab | false)[] = [
    { label: "spec", title: "Spec", render: doc("spec") },
    {
      label: "scenarios",
      title: "Scenarios",
      note: String(detail.ticket.scenarios.length || ""),
      render: doc("scenarios"),
    },
    { label: "plan", title: "Plan", render: doc("plan") },
    detail.runs.length > 0 && {
      label: "cost by agent",
      title: "Cost",
      render: () => <TicketSpend runs={detail.runs} />,
    },
    detail.merge_log.length > 0 && {
      label: "merge-log",
      title: "Merge log",
      render: () => <TicketMergeLog log={detail.merge_log} />,
    },
    { label: "history", title: "History", render: () => <TicketHistory moves={detail.moves} /> },
    { label: "details", title: "Details", render: () => <Facts project={project} detail={detail} /> },
  ];
  return <Tabs label="ticket sections" tabs={tabs.filter((t): t is Tab => t !== false)} />;
}

/** A loaded ticket: its overview with the ⋯ actions menu beside the title, what waits on it, what an action
 * opened or reported, then its turns and folds. */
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
