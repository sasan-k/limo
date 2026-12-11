import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";

import { getJson } from "@/api/client";
import type { Run, TicketDetail, TicketDocs } from "@/api/types";
import { BuildModelPicker } from "@/components/BuildModelPicker";
import { ErrorNote, Loading } from "@/components/Notice";
import { RichText } from "@/components/RichText";
import { RunContext } from "@/components/RunContext";
import { TicketResolver } from "@/components/ResolverAuditEntry";
import { RunMeta } from "@/components/RunMeta";
import { TicketMergeLog } from "@/components/TicketMergeLog";
import { TicketHistory } from "@/components/TicketMoves";
import { TicketApproval } from "@/components/TicketApproval";
import { TicketHold } from "@/components/TicketHold";
import { TicketSpend } from "@/components/TicketSpend";
import { Button } from "@/components/ui/button";
import { agentHue, HUE_SOFT, requirementHue } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";
import { Fold } from "@/components/Fold";
import { TicketActionBar } from "@/components/TicketActionBar";
import { TicketOverview } from "@/components/TicketOverview";
import { TicketTimeline } from "@/components/TicketTimeline";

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

function RunRow({ run }: { run: Run }) {
  return (
    <li className="flex flex-col gap-2 rounded-md border border-border p-3 text-sm">
      <span
        className={cn(
          "flex w-fit items-center gap-1.5 rounded-md px-1.5 leading-6 font-medium capitalize",
          HUE_SOFT[agentHue(run.agent)],
        )}
      >
        <AgentIcon agent={run.agent} className="size-3.5" />
        <span>{run.agent}</span>
      </span>
      <RunMeta run={run} />
      {run.error && <ErrorNote message={run.error} />}
      {run.note && <p className="text-muted-foreground">{run.note}</p>}
      {run.output && (
        <details>
          <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs">
            Output
          </summary>
          <RichText text={run.output} className="mt-1 max-h-64 overflow-auto text-xs" />
        </details>
      )}
      <RunContext runId={run.id} />
    </li>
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
function DocBody(props: { project: string; id: string; pick: "spec" | "scenarios" | "plan" }) {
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
      <TicketHold project={project} ticket={detail.ticket.id} runs={detail.runs} />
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
    <section
      aria-label="what this ticket changes"
      className="bg-tone-info-bg text-tone-info-fg flex flex-col gap-1 rounded-xl px-4 py-3"
    >
      <div className={cn("relative overflow-hidden", !all && "max-h-28")}>
        <RichText text={brief} className="text-sm leading-relaxed" />
        {!all && (
          <span
            aria-hidden
            className="from-tone-info-bg pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-linear-to-t"
          />
        )}
      </div>
      <button
        type="button"
        className="w-fit text-xs font-semibold hover:underline"
        onClick={() => setAll((a) => !a)}
      >
        {all ? "Show less" : "Show all"}
      </button>
    </section>
  );
}

function Body({ project, detail }: { project: string; detail: TicketDetail }) {
  const id = detail.ticket.id;
  return (
    <>
      <TicketTimeline detail={detail} />
      <Brief brief={detail.brief} />
      <div className="flex flex-col gap-3">
        <Fold label="spec" title="Spec" lazy>
          <DocBody project={project} id={id} pick="spec" />
        </Fold>
        <Fold label="scenarios" title="Scenarios" lazy note={detail.ticket.scenarios.join(" ")}>
          <DocBody project={project} id={id} pick="scenarios" />
        </Fold>
        <Fold label="plan" title="Plan" lazy>
          <DocBody project={project} id={id} pick="plan" />
        </Fold>
        <Fold label="runs" title="Runs" lazy note={String(detail.runs.length)}>
          {detail.runs.length === 0 ? (
            <p className="text-muted-foreground text-sm">No runs yet.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {detail.runs.map((run) => (
                <RunRow key={run.id} run={run} />
              ))}
            </ul>
          )}
        </Fold>
        <TicketSpend runs={detail.runs} />
        <TicketResolver project={project} ticket={id} />
        <TicketMergeLog log={detail.merge_log} />
        <TicketHistory moves={detail.moves} />
        <Fold label="details" title="Details">
          <Facts project={project} detail={detail} />
        </Fold>
      </div>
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
      {d && <TicketOverview project={project} detail={d} queued={props.queued} now={now} />}
      {d && <Waits project={project} detail={d} />}
      {d && <TicketActionBar project={project} queued={props.queued} detail={d} />}
      {d && <Body project={project} detail={d} />}
    </aside>
  );
}
